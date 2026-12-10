"""Phase 2 walk-forward hyperparameter search for the existing regressors.

Run python -m ml.tune after the capacity backtest. Requires Optuna and matplotlib.
The search and its artifacts are isolated from the serving models.
"""

import argparse
import json
from dataclasses import dataclass
from time import perf_counter

import lightgbm as lgb
import numpy as np
import pandas as pd

from ml.capacity_backtest import (
    OUTPUT as CAPACITY_OUTPUT, VARIANTS, add_trends, event_factors, period_points, volume_prediction,
)
from ml.config import HORIZONS, KEY, ML4_REPORTS, SEED, TEST_END, TEST_START, TRAIN_END, TUNING_END
from ml.evaluate import _load_models
from ml.events import declared_event_mask
from ml.features import add_context, build_features, relative_target
from ml.train import PARAMETERS, read_inputs, score_volumes, snapshot_hashes


OUTPUT = ML4_REPORTS / "phase2_tuning"
FOLDS = ((TRAIN_END, pd.Timestamp("2026-05-15T23:00:00+01:00")),
         (pd.Timestamp("2026-05-15T23:00:00+01:00"), TUNING_END))
TRIALS_PER_HORIZON = 8
THREAD_COUNT = 3


@dataclass
class Fold:
    train: lgb.Dataset
    validation: lgb.Dataset
    data: pd.DataFrame
    factors: np.ndarray
    metadata: dict


def regression_metrics(actual, predicted, normal):
    result = score_volumes(actual, predicted, normal)
    return {**result, "f2": f2_score(result)}


def f2_score(scores):
    tp, fn, fp = (scores[name] for name in ("tp", "fn", "fp"))
    denominator = 5 * tp + 4 * fn + fp
    return 5 * tp / denominator if denominator else None


def dataset(rows, columns, reference=None):
    weights = None if reference is not None else (1 + rows.normal) / (1 + rows.normal).mean()
    return lgb.Dataset(rows[columns], label=relative_target(rows.tx_count, rows.normal), weight=weights,
                       reference=reference, params={"feature_pre_filter": False, "max_bin": PARAMETERS["max_bin"]})


def fold_frames(tx, banks, events, effects, horizon):
    history = tx.loc[tx.ts.le(TUNING_END)]
    grid = build_features(history, horizon)
    lag = pd.Timedelta(hours=horizon)
    observations = history.set_index(KEY).reindex(pd.MultiIndex.from_frame(grid[KEY]))
    grid["tx_count"] = observations.tx_count.to_numpy()
    grid["train_ok"] = observations.train_target_ok.to_numpy()
    grid = grid.dropna(subset=["normal", "tx_count"]).reset_index(drop=True)
    origins = grid.ts - lag
    features = add_trends(add_context(grid, events, banks, origins, horizon))
    declared = declared_event_mask(events, features[KEY], features.ts)
    eligible = features.train_ok & ~declared
    for cutoff, end in FOLDS:
        train_rows = features.loc[eligible & features.ts.le(cutoff)]
        validation = features.loc[origins.ge(cutoff) & features.ts.gt(cutoff) & features.ts.le(end)]
        factors = event_factors(events, validation, validation.ts - lag, effects)
        yield train_rows, validation.copy(), factors, {
            "train_through": cutoff.isoformat(), "validation_from": validation.ts.min().isoformat(),
            "validation_through": validation.ts.max().isoformat(), "n_train": len(train_rows),
            "n_validation": len(validation),
        }


def make_folds(tx, banks, events, effects, horizon, columns):
    folds = []
    for train_rows, validation, factors, metadata in fold_frames(tx, banks, events, effects, horizon):
        training = dataset(train_rows, columns)
        test = dataset(validation, columns, reference=training)
        folds.append(Fold(training, test, validation, factors, metadata))
    return folds


def fit_on_fold(fold, settings, rounds):
    actual = fold.data.tx_count.to_numpy()
    normal = fold.data.normal.to_numpy()
    denominator = actual.sum()

    def volume_wape(raw, _):
        predicted = np.maximum(np.expm1(np.log1p(normal) + raw), 0) * fold.factors
        return "volume_wape", float(np.abs(predicted - actual).sum() / denominator), False

    model = lgb.train(settings, fold.train, num_boost_round=rounds, valid_sets=[fold.validation],
                      feval=volume_wape, callbacks=[lgb.early_stopping(30, verbose=False)])
    predicted = volume_prediction(model, fold.data) * fold.factors
    scores = regression_metrics(actual, predicted, normal)
    return scores, model.best_iteration


def suggested_parameters(trial):
    depth = trial.suggest_int("max_depth", 4, 9)
    leaf_budget = trial.suggest_int("leaf_budget", 15, 75)
    return {
        "max_depth": depth, "num_leaves": min(leaf_budget, 2 ** depth),
        "min_data_in_leaf": trial.suggest_int("min_data_in_leaf", 25, 150),
        "learning_rate": trial.suggest_float("learning_rate", 0.028, 0.10, log=True),
        "bagging_fraction": trial.suggest_float("bagging_fraction", 0.70, 1.0),
        "feature_fraction": trial.suggest_float("feature_fraction", 0.68, 1.0),
        "lambda_l1": trial.suggest_float("lambda_l1", 1e-6, 3.0, log=True),
        "lambda_l2": trial.suggest_float("lambda_l2", 0.1, 8.0, log=True),
        "min_gain_to_split": trial.suggest_float("min_gain_to_split", 0.0, 0.20),
    }


def run_search(folds, settings, horizon):
    import optuna

    study = optuna.create_study(
        direction="minimize", sampler=optuna.samplers.TPESampler(seed=SEED + horizon, n_startup_trials=4),
        pruner=optuna.pruners.MedianPruner(n_startup_trials=3, n_warmup_steps=0, n_min_trials=3),
    )

    def objective(trial):
        started = perf_counter()
        parameters = suggested_parameters(trial)
        rounds = trial.suggest_int("max_rounds", 280, 640, step=40)
        scores, iterations = [], []
        trial.set_user_attr("parameters", parameters)
        for index, fold in enumerate(folds):
            score, iteration = fit_on_fold(fold, {**settings, **parameters}, rounds)
            scores.append(score)
            iterations.append(iteration)
            trial.set_user_attr("fold_scores", scores)
            trial.set_user_attr("iterations", iterations)
            trial.set_user_attr("seconds", round(perf_counter() - started, 2))
            trial.report(float(np.mean([entry["wape"] for entry in scores])), step=index)
            if index + 1 < len(folds) and trial.should_prune():
                raise optuna.TrialPruned()
        return float(np.mean([entry["wape"] for entry in scores]))

    study.optimize(objective, n_trials=TRIALS_PER_HORIZON)
    study.trials_dataframe().to_csv(OUTPUT / f"trials_h{horizon}.csv", index=False)
    return study


def replay(tx, banks, events, effects, horizon, reference, challenger, use_events):
    features, origins = period_points(build_features(tx, horizon), banks, events, horizon, TEST_START, TEST_END)
    points = features[KEY].assign(normal=features.normal)
    index = pd.MultiIndex.from_frame(points[KEY])
    points["observed"] = tx.set_index(KEY).tx_count.reindex(index).to_numpy()
    points["baseline"] = features.lag_168.fillna(features.lag_336).fillna(features.lag_504)
    if points.baseline.isna().any():
        raise ValueError("Replay has a missing seasonal prediction")
    factors = event_factors(events, features, origins, effects) if use_events else np.ones(len(points))
    points["current"] = volume_prediction(reference, features) * factors
    points["challenger"] = volume_prediction(challenger, features) * factors
    points = points.dropna()
    scores = {name: regression_metrics(points.observed, points[name], points.normal)
              for name in ("baseline", "current", "challenger")}
    return points, scores


def baseline_validation(tx, horizon, expected_folds):
    grid = build_features(tx, horizon).merge(tx[[*KEY, "tx_count"]], on=KEY, validate="one_to_one")
    scores = []
    for (cutoff, end), expected in zip(FOLDS, expected_folds):
        first = cutoff + pd.Timedelta(hours=horizon)
        rows = grid.loc[grid.ts.between(first, end)].dropna(subset=["normal", "tx_count"])
        if len(rows) != expected["n_validation"]:
            raise ValueError("Seasonal baseline and LightGBM do not share the same validation points")
        prediction = rows.lag_168.fillna(rows.lag_336).fillna(rows.lag_504)
        if prediction.isna().any():
            raise ValueError("Validation has a missing seasonal prediction")
        scores.append(regression_metrics(rows.tx_count, prediction, rows.normal))
    return scores


def run_horizon(horizon):
    import optuna

    started = perf_counter()
    fingerprints = snapshot_hashes()
    _, originals, _ = _load_models()
    checkpoint = json.loads((CAPACITY_OUTPUT / "metrics.json").read_text(encoding="utf-8"))
    if checkpoint["source_sha256"] != fingerprints:
        raise ValueError("The current experiment uses different source data")
    tx, banks, events = read_inputs(TEST_END)
    learned = pd.read_csv(CAPACITY_OUTPUT / "event_factors.csv")
    effects = {name: rows.set_index("channel").factor.to_dict() for name, rows in learned.groupby("category")}
    record = checkpoint["horizons"][str(horizon)]
    old = originals[horizon]
    variant, _, uplift = record["selected"].partition("+")
    reference = old if variant == "previous" else lgb.Booster(
        model_file=str(CAPACITY_OUTPUT / f"selected_h{horizon}.txt")
    )
    params = {
        **PARAMETERS, "feature_pre_filter": False, "num_threads": THREAD_COUNT,
        "objective": old.params["objective"].split()[0],
    }
    reference_params = {**params, **VARIANTS.get(variant, {})}
    folds = make_folds(tx, banks, events, effects if uplift else {}, horizon, reference.feature_name())
    print(f"H{horizon}: folds {[fold.metadata for fold in folds]}", flush=True)
    reference_validation = []
    for fold in folds:
        score, iteration = fit_on_fold(fold, reference_params, 520 if variant != "previous" else 320)
        reference_validation.append({**score, "iterations": iteration})
    study = run_search(folds, params, horizon)
    best = study.best_trial
    best_params = {**params, **best.user_attrs["parameters"]}
    rounds = int(np.median(best.user_attrs["iterations"]))
    model = lgb.train(best_params, folds[0].train, num_boost_round=rounds)
    points, test = replay(tx, banks, events, effects, horizon, reference, model, bool(uplift))
    validation_previous = float(np.mean([score["wape"] for score in reference_validation]))
    result = {
        "horizon": horizon, "source_sha256": fingerprints, "optuna_version": optuna.__version__,
        "current": record["selected"], "folds": [fold.metadata for fold in folds],
        "attempted": len(study.trials), "complete": sum(t.state.name == "COMPLETE" for t in study.trials),
        "current_validation_wape": validation_previous, "current_validation_folds": reference_validation,
        "best_trial": best.number, "best_validation_wape": best.value, "best_validation_folds": best.user_attrs["fold_scores"],
        "current_parameters": reference_params, "best_parameters": best_params, "refit_iterations": rounds,
        "refit_through": TRAIN_END.isoformat(), "preferred_in_validation": "challenger" if best.value < validation_previous else "current",
        "test_from": points.ts.min().isoformat(), "test_through": points.ts.max().isoformat(), "test": test,
        "seconds": round(perf_counter() - started, 2),
    }
    incumbent = record["test_volume"][record["selected"]]
    np.testing.assert_allclose([test["current"]["wape"], test["current"]["mae"]],
                               [incumbent["wape"], incumbent["mae"]], rtol=1e-10, atol=1e-8)
    if snapshot_hashes() != fingerprints:
        raise RuntimeError("Source data changed during the tuning run")
    model.save_model(str(OUTPUT / f"challenger_h{horizon}.txt"))
    points.loc[points.ts.ge(points.ts.max().normalize() - pd.Timedelta(days=6))].to_csv(
        OUTPUT / f"example_h{horizon}.csv", index=False
    )
    (OUTPUT / f"metrics_h{horizon}.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"H{horizon} complete in {result['seconds']:.1f}s, best trial {best.number}, WAPE {best.value:.2%}", flush=True)


def write_report():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    rows, records = [], []
    checkpoint = json.loads((CAPACITY_OUTPUT / "metrics.json").read_text(encoding="utf-8"))
    tx, _, _ = read_inputs(TUNING_END)
    fingerprints = snapshot_hashes()
    fig, axes = plt.subplots(2, 3, figsize=(15, 7), layout="constrained")
    forecast_fig, forecast_axes = plt.subplots(1, 3, figsize=(15, 4.8), layout="constrained")
    for i, horizon in enumerate(HORIZONS):
        result = json.loads((OUTPUT / f"metrics_h{horizon}.json").read_text(encoding="utf-8"))
        if result["source_sha256"] != fingerprints or checkpoint["source_sha256"] != fingerprints:
            raise ValueError("Source data do not match the saved results")
        result["baseline_validation_folds"] = baseline_validation(tx, horizon, result["folds"])
        result["baseline_validation_wape"] = float(np.mean([x["wape"] for x in result["baseline_validation_folds"]]))
        original = checkpoint["horizons"][str(horizon)]["test_volume"]["previous"]
        if original["n"] != result["test"]["current"]["n"]:
            raise ValueError("The original LightGBM was evaluated on a different sample")
        result["test"]["original_ml4"] = {**original, "f2": f2_score(original)}
        records.append(result)
        rows.extend({"horizon": horizon, "model": name, **scores} for name, scores in result["test"].items())
        trials = pd.read_csv(OUTPUT / f"trials_h{horizon}.csv")
        complete = trials.loc[trials.state.eq("COMPLETE")]
        ax = axes[0, i]
        ax.scatter(complete.number, complete.value * 100, color="#2567a7", label="Essais complets")
        ax.axhline(result["current_validation_wape"] * 100, color="#8b5228", ls="--", label="Réglage actuel")
        ax.set(title=f"+{horizon} h · validation", xlabel="Essai Optuna", ylabel="WAPE (%)")
        ax.legend(fontsize=8)
        ax = axes[1, i]
        values = [result["test"][name]["wape"] * 100 for name in ("baseline", "current", "challenger")]
        ax.bar(["Baseline", "Actuel", "Challenger"], values, color=["#9d9d9d", "#8b5228", "#2567a7"])
        ax.set(title=f"+{horizon} h · rejeu historique", ylabel="WAPE (%)", ylim=(0, 32))
        for j, value in enumerate(values):
            ax.text(j, value + 0.5, f"{value:.2f}", ha="center")
        example = pd.read_csv(OUTPUT / f"example_h{horizon}.csv", parse_dates=["ts"])
        example = example.loc[example.bank_id.eq("BNK_02") & example.channel.eq("MOBILE")].sort_values("ts")
        ax = forecast_axes[i]
        for name, label, color, style in (
            ("observed", "Observé", "#26303c", "-"),
            ("current", "Actuel", "#8b5228", "--"),
            ("challenger", "Challenger", "#2567a7", "-"),
        ):
            ax.plot(example.ts, example[name], label=label, color=color, ls=style, lw=1.2)
        ax.set(title=f"+{horizon} h", ylabel="Transactions par heure")
        ax.tick_params(axis="x", rotation=25)
        ax.legend(fontsize=8)
    fig.savefig(OUTPUT / "tuning_comparison.png", dpi=150)
    plt.close(fig)
    forecast_fig.suptitle("BNK_02 · MOBILE · dernière semaine d’octobre")
    forecast_fig.savefig(OUTPUT / "tuning_forecasts.png", dpi=150)
    plt.close(forecast_fig)
    pd.DataFrame(rows).to_csv(OUTPUT / "comparison.csv", index=False)
    (OUTPUT / "report.json").write_text(json.dumps(records, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--horizon", type=int, choices=HORIZONS)
    parser.add_argument("--report", action="store_true")
    args = parser.parse_args()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    if args.report:
        write_report()
    elif args.horizon:
        run_horizon(args.horizon)
    else:
        for horizon in HORIZONS:
            run_horizon(horizon)
        write_report()


if __name__ == "__main__":
    main()
