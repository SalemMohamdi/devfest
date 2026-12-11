"""Compare the ML-7 engines on held-out terminal points and publish ML-8 selection."""

import json

import lightgbm as lgb
import numpy as np
import pandas as pd

from ml.bands import BAND_FILE, bounds
from ml.calibrate_bands import replay
from ml.clean import sha256
from ml.config import FORECAST_DECIMALS, HORIZONS, KEY, ML4_REPORTS, TEST_END, TEST_START, TRAIN_END, VALID_END, VALID_START
from ml.evaluate import _importance, _label_windows
from ml.features import build_features
from ml.predict import MODEL_DIRECTORY
from ml.selection import METRICS_FILE, json_fingerprint, select_engine
from ml.train import read_inputs, score_volumes, snapshot_hashes
from ml.uplift import UPLIFT_FILE, historical_uplift


ENGINE_COLUMNS = {"baseline": "seasonal_with_uplift", "model": "optimized_lightgbm"}


def score(rows):
    return {name: score_volumes(rows.observed, rows[name], rows.normal) for name in ENGINE_COLUMNS}


def horizon_report(rows, horizon, expected_count):
    scores = score(rows)
    selected = select_engine(scores["baseline"]["wape"], scores["model"]["wape"])
    coverage = {name: float(rows[f"{name}_covered"].mean()) if len(rows) else None for name in ENGINE_COLUMNS}
    key = "model" if selected == "lightgbm" else "baseline"
    return {
        "horizon": f"{horizon}h", "n_forecasts": expected_count, "missing_targets": expected_count - len(rows),
        "unavailable_predictions": 0, **scores, "selected": selected, "coverage_80": coverage[key],
        "coverage_by_engine": coverage,
        "peak_recall": {key: value["peak_recall"] for key, value in scores.items()},
        "false_alarm_rate": {key: value["false_alarm_rate"] for key, value in scores.items()},
    }


def main():
    fingerprints = snapshot_hashes()
    bands = json.loads(BAND_FILE.read_text(encoding="utf-8"))
    uplift = historical_uplift(json.loads(UPLIFT_FILE.read_text(encoding="utf-8")))
    band_hash = json_fingerprint(bands)
    uplift_hash = json_fingerprint(uplift)
    if (bands["source_sha256"] != fingerprints or uplift["source_sha256"] != fingerprints
            or bands.get("uplift_sha256") != uplift_hash):
        raise ValueError("Recalibrate the bands with the current models and declared-event table first")
    models = {}
    for h in HORIZONS:
        path = MODEL_DIRECTORY / f"model_h{h}.txt"
        if sha256(path) != bands["optimized_model_sha256"][str(h)]:
            raise ValueError(f"Model H{h} differs from the booster used to calibrate the bands")
        models[h] = lgb.Booster(model_file=str(path))
    tx, banks, events = read_inputs(TEST_END)
    grids = {h: build_features(tx, h).set_index(KEY, drop=False) for h in HORIZONS}
    terminal_parts, label_parts = [], []
    print("Comparing both serving engines on July–October replay", flush=True)
    for batch in replay(tx, banks, events, models, uplift, grids, TEST_START, TEST_END):
        points = batch.rename(columns={column: name for name, column in ENGINE_COLUMNS.items()})
        compare = points[["observed", "normal", *ENGINE_COLUMNS]]
        if not np.isfinite(compare.to_numpy(dtype=float)).all():
            raise ValueError("Nonfinite predictions or observations on the shared evaluation sample")
        label_parts.append(points[["ts", "bank_id", "channel", "lead", "observed", "normal", *ENGINE_COLUMNS]])
        last = points.loc[points.lead.eq(points.horizon)].copy()
        for name, engine in ENGINE_COLUMNS.items():
            low, high = bounds(last[name], last.lead, last.channel, bands["engines"][engine], last.uncertainty)
            last[f"{name}_covered"] = last.observed.between(
                np.round(low, FORECAST_DECIMALS), np.round(high, FORECAST_DECIMALS)
            )
        terminal_parts.append(last)
    terminal = pd.concat(terminal_parts, ignore_index=True)
    trajectory = pd.concat(label_parts, ignore_index=True)
    origins = pd.date_range(TEST_START - pd.Timedelta(hours=1), TEST_END - pd.Timedelta(hours=max(HORIZONS)),
                            freq=f"{bands['origin_step_hours']}h")
    expected_count = len(origins) * tx[["bank_id", "channel"]].drop_duplicates().shape[0]
    reports = [horizon_report(terminal.loc[terminal.horizon.eq(h)], h, expected_count) for h in HORIZONS]
    channels = [{"horizon": f"{h}h", "channel": str(channel), **score(rows)}
                for (h, channel), rows in terminal.groupby(["horizon", "channel"], observed=True)]
    for h, report in zip(HORIZONS, reports):
        calibration_wape = bands["terminal_wape"][str(h)]
        np.testing.assert_allclose(
            [report[name]["wape"] for name in ENGINE_COLUMNS],
            [calibration_wape[engine] for engine in ENGINE_COLUMNS.values()], rtol=1e-10,
        )
        print(f"H{h} {report['baseline']['n']} points: {report['baseline']['wape']:.2%} vs "
              f"{report['model']['wape']:.2%}, selected={report['selected']}", flush=True)
    if (fingerprints != snapshot_hashes() or
            band_hash != json_fingerprint(json.loads(BAND_FILE.read_text(encoding="utf-8"))) or
            uplift_hash != json_fingerprint(historical_uplift(json.loads(UPLIFT_FILE.read_text(encoding="utf-8"))))):
        raise RuntimeError("A source file changed during the held-out comparison")
    previous = json.loads(METRICS_FILE.read_text(encoding="utf-8")) if METRICS_FILE.exists() else {}
    if previous.get("stage") == "ML-4 benchmark":
        (ML4_REPORTS / "benchmark_metrics.json").write_bytes(METRICS_FILE.read_bytes())
    payload = {
        "stage": "ML-8 serving selection",
        "split": {"train": [tx.ts.min().date().isoformat(), TRAIN_END.date().isoformat()],
                  "val": [VALID_START.date().isoformat(), VALID_END.date().isoformat()],
                  "test": [TEST_START.date().isoformat(), TEST_END.date().isoformat()]},
        "protocol": {"origin_step_hours": bands["origin_step_hours"], "test_origins": len(origins),
                     "first_origin": origins[0].isoformat(), "last_origin": origins[-1].isoformat(),
                     "terminal": "Same observed bank × channel targets at leads 1, 24 and 168",
                     "baseline_engine": ENGINE_COLUMNS["baseline"], "model_engine": ENGINE_COLUMNS["model"],
                     "wape_unit": "fraction", "coverage_80": "terminal lead of the selected engine",
                     "peak_truth": "Observed volume at least 30% above usual level and at least 100 tx/h",
                     "holdout_note": "July–October was previously examined. November is excluded."},
        "serving_selection": {"quantiles_sha256": band_hash, "evaluated_through": TEST_END.isoformat(),
                              "rule": "lightgbm only if model.wape < baseline.wape"},
        "source_sha256": fingerprints, "horizons": reports, "by_channel": channels,
        "labels": _label_windows(trajectory), "feature_importance": _importance(models),
    }
    if previous.get("release", {}).get("quantiles_sha256") == band_hash:
        payload["release"] = previous["release"]
    staged = METRICS_FILE.with_suffix(".tmp")
    staged.write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    staged.replace(METRICS_FILE)


if __name__ == "__main__":
    main()
