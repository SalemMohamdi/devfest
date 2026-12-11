"""Fit ML-4 benchmark boosters using only train and May tuning observations."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import lightgbm as lgb
import numpy as np
import pandas as pd

from ml.clean import sha256
from ml.config import (
    BACKTEST_HISTORY_HOURS, BANK_FEATURES, HORIZONS, KEY, ML4_MODELS, PEAK_MIN_VOLUME, PEAK_PCT,
    RAW, SEED, TRAIN_END, TUNING_END, TX_CLEAN, VALID_START, validate_config,
)
from ml.events import EVENT_FEATURES, EventHistory, declared_event_mask, normalize_events
from ml.features import TIME_COLUMNS, add_context, build_features, feature_columns, feature_manifest, relative_target
from ml.predict import forecast

THREADS = min(4, os.cpu_count() or 1)
BOOST_ROUNDS = 320
STOPPING_ROUNDS = 35
PARAMETERS = {
    "metric": "None", "learning_rate": 0.05, "num_leaves": 31, "max_depth": 8,
    "min_data_in_leaf": 40, "max_bin": 63, "feature_fraction": 0.85,
    "bagging_fraction": 0.90, "bagging_freq": 1, "lambda_l2": 1.0, "verbosity": -1,
    "num_threads": THREADS, "deterministic": True, "force_col_wise": True, "seed": SEED,
}
LABEL_COLUMNS = ("lbl_pic_evenement", "lbl_pic_inexplique", "lbl_incident_baisse", "lbl_maintenance")
TIME_ID_COLUMNS = ("bank_id", "channel", "bank_channel", *TIME_COLUMNS)


@dataclass(frozen=True)
class Candidate:
    name: str
    features: str
    objective: str
    target: str
    eligible: bool = False


CANDIDATES = (
    Candidate("time_identity", "time", "regression_l1", "volume"),
    Candidate("history", "history", "regression_l1", "ratio"),
    Candidate("history_bank", "bank", "regression_l1", "ratio"),
    Candidate("calendar_ratio_l1", "full", "regression_l1", "ratio", True),
    Candidate("calendar_ratio_l2", "full", "regression_l2", "ratio", True),
    Candidate("calendar_volume_poisson", "full", "poisson", "volume"),
)


def read_inputs(cutoff=None):
    filters = None if cutoff is None else [("ts", "<=", cutoff)]
    tx = pd.read_parquet(TX_CLEAN, columns=[*KEY, "tx_count", "train_target_ok", *LABEL_COLUMNS], filters=filters)
    banks = pd.read_csv(RAW / "banks.csv", encoding="utf-8")
    calendar, declared, audit = (pd.read_csv(RAW / f"{name}.csv", encoding="utf-8")
                                 for name in ("calendar_events", "declared_events", "event_audit_log"))
    return tx, banks, EventHistory(normalize_events(calendar, declared), audit)


def snapshot_hashes():
    return {
        "tx_clean": sha256(TX_CLEAN),
        **{name: sha256(RAW / f"{name}.csv")
           for name in ("banks", "calendar_events", "declared_events", "event_audit_log")},
    }


def _divide(numerator, denominator):
    return float(numerator / denominator) if denominator else None


def peak_flags(values, normal):
    y, level = np.asarray(values), np.asarray(normal)
    return (level > 0) & (y >= level * (1 + PEAK_PCT)) & (y >= PEAK_MIN_VOLUME)


def score_volumes(actual, predicted, normal):
    """Compute volume and peak metrics on the caller's common observed sample."""
    y, yhat, n_level = (np.asarray(values, dtype=float) for values in (actual, predicted, normal))
    if not (len(y) == len(yhat) == len(n_level)) or not (np.isfinite(y).all() and np.isfinite(yhat).all()):
        raise ValueError("Scoring requires aligned, finite observed and forecast volumes")
    errors = yhat - y
    observed_peak, forecast_peak = peak_flags(y, n_level), peak_flags(yhat, n_level)
    tp = int((observed_peak & forecast_peak).sum())
    fp = int((~observed_peak & forecast_peak).sum())
    fn = int((observed_peak & ~forecast_peak).sum())
    tn = len(y) - tp - fp - fn
    mse = _divide(np.square(errors).sum(), len(y))
    return {
        "n": len(y), "mae": _divide(np.abs(errors).sum(), len(y)),
        "rmse": None if mse is None else float(np.sqrt(mse)),
        "wape": _divide(np.abs(errors).sum(), y.sum()), "bias": _divide(errors.sum(), len(y)),
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": _divide(tp, tp + fp), "peak_recall": _divide(tp, tp + fn),
        "f1": _divide(2 * tp, 2 * tp + fp + fn), "fpr": _divide(fp, fp + tn),
        "false_alarm_rate": _divide(fp, tp + fp),
    }


def to_volume(prediction, normal, *, target="ratio"):
    prediction = np.asarray(prediction, dtype=float)
    if target == "ratio":
        prediction = np.expm1(np.log1p(np.asarray(normal, dtype=float)) + prediction)
    return np.clip(prediction, 0.0, None)


def _columns(horizon, family):
    full = feature_columns(horizon)
    if family == "full":
        return full
    if family == "time":
        return list(TIME_ID_COLUMNS)
    excluded = set(EVENT_FEATURES)
    if family == "history":
        excluded.update(("bank_type", "channel_age_days", *BANK_FEATURES))
    return [name for name in full if name not in excluded]


def prepare_training(tx, banks, events, horizon):
    if tx.ts.gt(TUNING_END).any():
        raise ValueError("The fitting input exceeds the May tuning cutoff")
    grid = build_features(tx, horizon)
    origins = grid.ts - pd.Timedelta(hours=horizon)
    observed = tx.set_index(KEY).reindex(pd.MultiIndex.from_frame(grid[KEY]))
    normal_known = grid.normal.notna().to_numpy() & observed.tx_count.notna().to_numpy()
    fit_eligible = grid.ts.le(TRAIN_END).to_numpy() & normal_known
    fit_mask = pd.Series(fit_eligible & observed.train_target_ok.to_numpy(), index=grid.index)
    # Declarations affect the target only and never enter the predictor matrix.
    fit_mask.loc[fit_mask] = ~declared_event_mask(events, grid.loc[fit_mask, KEY], grid.loc[fit_mask, "ts"])
    tune_mask = grid.ts.ge(VALID_START) & grid.ts.le(TUNING_END) & origins.ge(TRAIN_END) & normal_known
    sample = fit_mask | tune_mask
    features = add_context(grid.loc[sample], events, banks, origins.loc[sample], horizon)
    features["tx_count"] = observed.tx_count.to_numpy()[sample]
    return features.loc[fit_mask.reindex(features.index)], features.loc[tune_mask.reindex(features.index)]


def _baseline_on_tune(tune, tx, banks, horizon):
    baseline = tune["lag_168"].fillna(tune["lag_336"]).fillna(tune["lag_504"])
    missing = tune.loc[baseline.isna(), KEY]
    # Most observations have a weekly lag. Use the served baseline for rarer fallback cases.
    for target, rows in missing.groupby("ts"):
        origin = target - pd.Timedelta(hours=horizon)
        past = tx.loc[tx.ts.gt(origin - pd.Timedelta(hours=BACKTEST_HISTORY_HOURS)) & tx.ts.le(origin)]
        points = forecast(past, pd.DataFrame(), banks, origin, rows.bank_id.unique().tolist())
        terminal = points.loc[points.lead.eq(horizon)].set_index(KEY)
        baseline.loc[rows.index] = terminal.reindex(pd.MultiIndex.from_frame(rows[KEY])).yhat.to_numpy()
    return baseline


def _fit_candidate(candidate, train, tune, horizon):
    columns = _columns(horizon, candidate.features)
    weights = None
    if candidate.target == "ratio":
        y_train = relative_target(train.tx_count, train.normal)
        y_tune = relative_target(tune.tx_count, tune.normal)
        weights = 1 + train.normal
        weights = weights / weights.mean()
    else:
        y_train, y_tune = train.tx_count, tune.tx_count

    tuning_volume = tune.tx_count.to_numpy()
    tuning_normal = tune.normal.to_numpy()

    def volume_wape(prediction, _dataset):
        restored = to_volume(prediction, tuning_normal, target=candidate.target)
        return "volume_wape", float(np.abs(tuning_volume - restored).sum() / tuning_volume.sum()), False

    training = lgb.Dataset(train[columns], label=y_train, weight=weights)
    validation = lgb.Dataset(tune[columns], label=y_tune, reference=training)
    started = perf_counter()
    booster = lgb.train({**PARAMETERS, "objective": candidate.objective}, training,
                        num_boost_round=BOOST_ROUNDS, valid_sets=[validation],
                        callbacks=[lgb.early_stopping(STOPPING_ROUNDS, verbose=False)], feval=volume_wape)
    prediction = to_volume(booster.predict(tune[columns], num_threads=THREADS),
                           tuning_normal, target=candidate.target)
    scores = score_volumes(tuning_volume, prediction, tuning_normal)
    return booster, {
        "candidate": candidate.name, "objective": candidate.objective, "target": candidate.target,
        "feature_set": candidate.features, "eligible_for_benchmark": candidate.eligible,
        "features": len(columns), "best_iteration": booster.best_iteration,
        "seconds": round(perf_counter() - started, 3), **scores,
    }


def _train_horizon(tx, banks, events, horizon, directory):
    train, tune = prepare_training(tx, banks, events, horizon)
    if train.empty or tune.empty or tune.tx_count.sum() <= 0:
        raise ValueError(f"Inadequate supervised data for H{horizon}")
    baseline = _baseline_on_tune(tune, tx, banks, horizon)
    scores = [{"candidate": "seasonal_baseline", **score_volumes(tune.tx_count, baseline, tune.normal)}]
    best = None
    best_scores = None
    for candidate in CANDIDATES:
        model, row = _fit_candidate(candidate, train, tune, horizon)
        scores.append(row)
        print(f"H{horizon} {candidate.name}: WAPE {row['wape']:.2%}, "
              f"{row['best_iteration']} rounds, {row['seconds']:.2f}s", flush=True)
        if candidate.eligible and (best_scores is None or row["wape"] < best_scores["wape"]):
            best, best_scores = model, row
    path = directory / f"model_h{horizon}.txt"
    best.save_model(str(path))
    restored = lgb.Booster(model_file=str(path))
    sample = tune[best.feature_name()].iloc[:128]
    np.testing.assert_allclose(best.predict(sample, num_threads=THREADS),
                               restored.predict(sample, num_threads=THREADS), rtol=0, atol=0)
    return {
        "file": path.name, "sha256": sha256(path), "tuning_winner": best_scores["candidate"],
        "iterations": best_scores["best_iteration"], "manifest": feature_manifest(tune, horizon),
        "n_train": len(train), "n_tuning": len(tune), "first_tuning_target": tune.ts.min().isoformat(),
        "last_tuning_target": tune.ts.max().isoformat(), "ablation": scores,
    }


def main():
    validate_config()
    started = perf_counter()
    hashes = snapshot_hashes()
    tx, banks, events = read_inputs(TUNING_END)
    ML4_MODELS.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=ML4_MODELS.parent, prefix="ml4-train-") as staged:
        directory = Path(staged)
        artifacts = {str(h): _train_horizon(tx, banks, events, h, directory) for h in reversed(HORIZONS)}
        if snapshot_hashes() != hashes:
            raise RuntimeError("A source file changed during training")
        payload = {
            "stage": "ML-4 benchmark", "training_cutoff": TRAIN_END.isoformat(),
            "tuning_cutoff": TUNING_END.isoformat(), "inputs_sha256": hashes,
            "versions": {"lightgbm": lgb.__version__, "pandas": pd.__version__, "numpy": np.__version__},
            "parameters": PARAMETERS, "max_rounds": BOOST_ROUNDS, "stopping_rounds": STOPPING_ROUNDS,
            "train_seconds": round(perf_counter() - started, 3), "horizons": artifacts,
        }
        manifest = directory / "manifest.json"
        manifest.write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        for artifact in artifacts.values():
            (directory / artifact["file"]).replace(ML4_MODELS / artifact["file"])
        manifest.replace(ML4_MODELS / manifest.name)
    print(f"Three benchmark boosters saved in {payload['train_seconds']:.2f}s to {ML4_MODELS}", flush=True)


if __name__ == "__main__":
    main()
