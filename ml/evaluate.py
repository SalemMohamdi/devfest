"""Rolling-origin benchmark of the ML-4 LightGBM boosters and the served ML-2 baseline."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import lightgbm as lgb
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from ml.clean import sha256
from ml.config import (
    ARTIFACTS, BACKTEST_HISTORY_HOURS, BACKTEST_ORIGIN_STEP_HOURS, CHANNELS, HISTORY_START,
    HORIZONS, KEY, LABEL_TYPES, ML4_MODELS, ML4_REPORTS, MODELS, PEAK_MIN_VOLUME, PEAK_PCT, RAW, TEST_END,
    TEST_START, TRAIN_END, TUNING_END, VALID_END, VALID_START,
)
from ml.features import add_context, build_features, feature_manifest
from ml.predict import seasonal_forecast
from ml.train import THREADS, peak_flags, read_inputs, score_volumes, snapshot_hashes, to_volume

PREDICTION_COLUMNS = (
    "as_of", *KEY, "lead", "baseline", "lo", "hi", "normal", "model", "observed", "calendar_active",
)


def origins_for_period(start, end):
    """Forecast on a shared schedule with every lead inside the evaluation period."""
    return pd.date_range(start - pd.Timedelta(hours=1), end - pd.Timedelta(hours=max(HORIZONS)),
                         freq=f"{BACKTEST_ORIGIN_STEP_HOURS}h")


def origin_batches(origins):
    # Interleave the schedule so every temporal batch has distinct (ts, bank, channel)
    # keys. Different batches can legitimately score the same target at a different origin.
    stride = (max(HORIZONS) + BACKTEST_ORIGIN_STEP_HOURS - 1) // BACKTEST_ORIGIN_STEP_HOURS
    for offset in range(min(stride, len(origins))):
        yield origins[offset::stride]


def _baseline_block(tx, banks, origins):
    scope = banks.bank_id.tolist()
    frames = []
    events = pd.DataFrame()
    for origin in origins:
        lookback = origin - pd.Timedelta(hours=BACKTEST_HISTORY_HOURS)
        past = tx.loc[tx.ts.gt(lookback) & tx.ts.le(origin), [*KEY, "tx_count"]]
        points = seasonal_forecast(past, events, banks, origin, scope)
        frames.append(points.loc[:, [*KEY, "lead", "baseline", "lo", "hi", "normal"]].assign(as_of=origin))
    result = pd.concat(frames, ignore_index=True)
    if result.duplicated(KEY).any():
        raise ValueError("Backtest batch contains overlapping targets")
    return result


def _model_block(baseline, lookups, boosters, manifests, banks, events):
    parts = []
    for first, last, horizon in MODELS.values():
        points = baseline.loc[baseline.lead.between(first, last)].reset_index(drop=True)
        lookup = lookups[horizon].reindex(pd.MultiIndex.from_frame(points[KEY])).reset_index(drop=True)
        if lookup.ts.isna().any():
            raise ValueError("Backtest targets missing from the active feature grid")
        features = add_context(lookup, events, banks, points.as_of, horizon)
        manifest = manifests[horizon]
        if feature_manifest(features, horizon) != manifest:
            raise ValueError(f"Feature schema differs from the fitted model for H{horizon}")
        trained = boosters[horizon]
        ratios = trained.predict(features[manifest["columns"]], num_threads=THREADS)
        points["model"] = to_volume(ratios, features.normal)
        points["calendar_active"] = features.event_count.gt(0)
        parts.append(points)
    return pd.concat(parts, ignore_index=True)


def _write_predictions(path, tx, banks, events, origins, lookups, boosters, manifests):
    observations = tx.set_index(KEY).tx_count
    writer = None
    try:
        for origins_batch in origin_batches(origins):
            baseline = _baseline_block(tx, banks, origins_batch)
            points = _model_block(baseline, lookups, boosters, manifests, banks, events)
            # Future observations are used here for scoring, after both forecasts are frozen.
            points["observed"] = observations.reindex(pd.MultiIndex.from_frame(points[KEY])).to_numpy()
            table = pa.Table.from_pandas(points.loc[:, list(PREDICTION_COLUMNS)], preserve_index=False)
            if writer is None:
                writer = pq.ParquetWriter(path, table.schema, compression="zstd")
            writer.write_table(table)
    finally:
        if writer is not None:
            writer.close()


def _common_sample(points):
    rows = points.dropna(subset=["model", "observed"])
    return rows.loc[np.isfinite(rows.model) & np.isfinite(rows.baseline)]


def comparison(points):
    observed = points.observed.notna()
    rows = _common_sample(points)
    return {
        "n_forecasts": len(points), "missing_targets": int((~observed).sum()),
        "unavailable_predictions": int(observed.sum()) - len(rows),
        "baseline": score_volumes(rows.observed, rows.baseline, rows.normal),
        "model": score_volumes(rows.observed, rows.model, rows.normal),
    }


def _bank_total_terminal(points):
    group = points.groupby(["as_of", "bank_id"], observed=True)
    size = group.size()
    complete = group["observed"].count().eq(size) & group["model"].count().eq(size)
    totals = group[["observed", "model", "baseline", "normal"]].sum().loc[complete]
    return comparison(totals)


def _horizon_report(points, horizon):
    terminal = points.loc[points.lead.eq(horizon)]
    final = comparison(terminal)
    baseline, model = final["baseline"], final["model"]
    return {
        "horizon": f"{horizon}h", **final,
        "selected": None, "coverage_80": None,
        "peak_recall": {key: item["peak_recall"] for key, item in (("baseline", baseline), ("model", model))},
        "false_alarm_rate": {key: item["false_alarm_rate"] for key, item in (("baseline", baseline), ("model", model))},
        "terminal_bank_totals": _bank_total_terminal(terminal),
        "trajectory": comparison(points.loc[points.lead.le(horizon)]),
        "terminal_by_calendar": {"active": comparison(terminal.loc[terminal.calendar_active]),
                                 "inactive": comparison(terminal.loc[~terminal.calendar_active])},
    }


def _by_channel(points):
    output = []
    for horizon in HORIZONS:
        rows = points.loc[points.lead.eq(horizon)]
        for channel in CHANNELS:
            metrics = comparison(rows.loc[rows.channel.eq(channel)])
            output.append({"horizon": f"{horizon}h", "channel": channel, **metrics,
                           "baseline_wape": metrics["baseline"]["wape"], "model_wape": metrics["model"]["wape"]})
    return output


def _bank_channel_report(points):
    rows = []
    for (horizon, bank_id, channel), group in points.loc[points.lead.isin(HORIZONS)].groupby(
            ["lead", "bank_id", "channel"], observed=True):
        scored = comparison(group)
        for name in ("baseline", "model"):
            rows.append({"horizon": f"{horizon}h", "bank_id": bank_id, "channel": channel,
                         "candidate": name, **scored[name]})
    return pd.DataFrame(rows)


def _label_windows(points):
    labels = pd.read_csv(RAW / "peak_labels_train.csv", encoding="utf-8")
    report = []
    for horizon in HORIZONS:
        rows = _common_sample(points.loc[points.lead.le(horizon)])
        for raw, label in LABEL_TYPES.items():
            windows = labels.loc[labels.label_type.eq(raw)]
            both = []
            for window in windows.itertuples(index=False):
                first, last = pd.Timestamp(window.start_datetime), pd.Timestamp(window.end_datetime)
                if last < TEST_START or first > TEST_END:
                    continue
                mask = rows.ts.between(first, last) & rows.channel.eq(window.channel)
                if pd.notna(window.bank_id):
                    mask &= rows.bank_id.eq(window.bank_id)
                subset = rows.loc[mask]
                if not subset.empty:
                    both.append([int(peak_flags(subset[name], subset.normal).any()) for name in ("baseline", "model")])
            counts = {name: sum(window[i] for window in both) for i, name in enumerate(("baseline", "model"))}
            shares = {name: hits / len(both) if both else None for name, hits in counts.items()}
            report.append({"horizon": f"{horizon}h", "label_type": label, "windows": len(both),
                           "windows_with_predicted_peak": counts, "peak_share": shares,
                           "detected_share": shares["model"] if label.startswith("pic_") else None,
                           "flagged_as_deviation_share": None})
    return report


def _importance(boosters):
    results = []
    for horizon, model in boosters.items():
        gains = model.feature_importance("gain")
        fraction = gains / gains.sum() if gains.sum() else gains
        ordered = sorted(zip(model.feature_name(), fraction), key=lambda item: (-item[1], item[0]))
        results.extend({"horizon": f"{horizon}h", "feature": name, "gain": float(gain)}
                       for name, gain in ordered[:15])
    return results


def _load_models():
    training = json.loads((ML4_MODELS / "manifest.json").read_text(encoding="utf-8"))
    if training["inputs_sha256"] != snapshot_hashes():
        raise ValueError("Source fingerprints differ from training. Run python -m ml.train again.")
    boosters, manifests = {}, {}
    for horizon in HORIZONS:
        record = training["horizons"][str(horizon)]
        path = ML4_MODELS / record["file"]
        if sha256(path) != record["sha256"]:
            raise ValueError(f"Benchmark model for H{horizon} differs from its training manifest")
        boosters[horizon] = lgb.Booster(model_file=str(path))
        manifests[horizon] = record["manifest"]
        if boosters[horizon].feature_name() != manifests[horizon]["columns"]:
            raise ValueError(f"Benchmark model for H{horizon} has different feature names")
    return training, boosters, manifests


def main():
    started = perf_counter()
    training, boosters, manifests = _load_models()
    tx, banks, events = read_inputs(TEST_END)
    lookups = {horizon: build_features(tx, horizon).set_index(KEY, drop=False) for horizon in HORIZONS}
    validation = origins_for_period(VALID_START, TUNING_END)
    test = origins_for_period(TEST_START, TEST_END)
    ML4_REPORTS.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=ML4_REPORTS, prefix="evaluation-") as staged:
        directory = Path(staged)
        validation_path = directory / "validation_predictions.parquet"
        test_path = directory / "test_predictions.parquet"
        print(f"Validation replay: {len(validation)} origins", flush=True)
        _write_predictions(validation_path, tx, banks, events, validation, lookups, boosters, manifests)
        print(f"Test replay: {len(test)} origins", flush=True)
        _write_predictions(test_path, tx, banks, events, test, lookups, boosters, manifests)
        del lookups
        validated = pd.read_parquet(validation_path)
        validation_scores = [_horizon_report(validated, h) for h in HORIZONS]
        del validated
        tested = pd.read_parquet(test_path)
        horizons = [_horizon_report(tested, h) for h in HORIZONS]
        _bank_channel_report(tested).to_csv(directory / "test_by_bank_channel.csv", index=False)
        metrics = {
            "stage": "ML-4 benchmark",
            "split": {
                "train": [HISTORY_START.date().isoformat(), TRAIN_END.date().isoformat()],
                "val": [VALID_START.date().isoformat(), VALID_END.date().isoformat()],
                "test": [TEST_START.date().isoformat(), TEST_END.date().isoformat()],
            },
            "protocol": {
                "tuning_end": TUNING_END.isoformat(), "origin_step_hours": BACKTEST_ORIGIN_STEP_HOURS,
                "history_hours_from_origin_for_baseline": BACKTEST_HISTORY_HOURS,
                "validation_origins": len(validation), "test_origins": len(test),
                "test_first_origin": test.min().isoformat(), "test_last_origin": test.max().isoformat(),
                "grain": "origin × bank × channel × hourly target",
                "terminal": "only the last lead; baseline and model scored at identical observed targets",
                "trajectory": "all leads through the horizon; the same target from different origins is scored per issuance",
                "wape_unit": "fraction", "peak_min_volume": PEAK_MIN_VOLUME, "peak_increase": PEAK_PCT,
                "false_alarm_rate": "FP / (TP + FP)", "fpr": "FP / (FP + TN)",
                "train_seconds": training["train_seconds"], "evaluation_seconds": round(perf_counter() - started, 3),
            },
            "horizons": horizons, "validation": validation_scores,
            "by_channel": _by_channel(tested), "labels": _label_windows(tested),
            "feature_importance": _importance(boosters),
            "ablation": {h: record["ablation"] for h, record in training["horizons"].items()},
            "benchmark_models": {
                h: {name: record[name] for name in ("file", "sha256", "tuning_winner", "iterations", "n_train", "n_tuning")}
                for h, record in training["horizons"].items()
            },
            "inputs_sha256": training["inputs_sha256"],
            "versions": training["versions"],
            "limitations": [
                "June calibration is reserved for ML-5. coverage_80 and deviation-band scores are pending.",
                "Model selection against the baseline is reserved for ML-8.",
                "The benchmark omits declared-event uplift. Balanced test origins are sampled every six hours.",
                "Peak labels are partial; threshold-based scores and labelled-window scores describe different samples.",
                "Labeled maintenance and incident windows stay in scoring. November observed volumes are reserved for the jury.",
            ],
        }
        metrics["protocol"]["evaluation_seconds"] = round(perf_counter() - started, 3)
        report = directory / "metrics.json"
        report.write_text(json.dumps(metrics, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        if snapshot_hashes() != training["inputs_sha256"]:
            raise RuntimeError("A source file changed during evaluation")
        for file in (validation_path, test_path, directory / "test_by_bank_channel.csv"):
            file.replace(ML4_REPORTS / file.name)
        report.replace(ARTIFACTS / "metrics.json")
    for row in horizons:
        print(f"{row['horizon']}: n={row['model']['n']:,} "
              f"baseline WAPE={row['baseline']['wape']:.4%}, model WAPE={row['model']['wape']:.4%}", flush=True)
    print(f"Benchmark completed in {metrics['protocol']['evaluation_seconds']:.2f}s", flush=True)


if __name__ == "__main__":
    main()
