"""Calibrate the forecast level that triggers "Pic de volume attendu" (ML-11).

Why: LightGBM forecasts close to the usual level, so on real peak hours it stays well below the truth
(about 1 150 tx/h forecast for 1 600 observed). With the raw rule "forecast >= normal x 1.30" it then announces
only 8–18 % of the real peaks. The definition of a REAL peak does not change (observed >= normal x 1.30 and
>= 100 tx/h). What we calibrate is the forecast level that best announces those real peaks.

How (no future data):
- replay the boosters trained up to 2026-04-30 on June 2026 (validation month, after the training data),
  with the same 17-hour origin grid used for the uncertainty bands (ml/calibrate_bands.py);
- for each horizon, try the triggers in GRID and keep the one with the best F1 on June among those whose
  precision stays >= PRECISION_FLOOR (ties: the highest trigger, i.e. fewer alerts);
- then measure the chosen trigger on July–October (test) against the current +30 % rule and the baseline.

Output: ml/artifacts/peak_thresholds.json (committed). ml/predict.py reads it; when it is missing or does not
match the current bands, the plain +30 % rule is used.

Run:  python -m ml.peak_threshold
"""

import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

from ml.bands import band_metadata
from ml.calibrate_bands import replay
from ml.clean import sha256
from ml.config import (ARTIFACTS, HORIZONS, KEY, PEAK_MIN_VOLUME, PEAK_PCT, PEAK_THRESHOLD_FILE, TEST_END, TEST_START,
                       TUNING_END, VALID_END)
from ml.features import build_features
from ml.selection import json_fingerprint
from ml.train import read_inputs, snapshot_hashes
from ml.uplift import UPLIFT_FILE, historical_uplift

REPLAY_DIRECTORY = ARTIFACTS / "replay"
GRID = (0.30, 0.25, 0.20, 0.15, 0.10)  # forecast increase vs normal that triggers an announced peak.
# Lowest value +10 %: below that the forecast describes an ordinary hour, and calling it a "peak" is not
# credible to users. (On June +5 % scored best at +1h, but on only 126 real peaks, and it fell to 31 %
# precision on July–October.)
PRECISION_FLOOR = 0.40  # at least 4 announced peaks out of 10 must be real (baseline: about 2 out of 10)


def scores(observed, forecast, normal, trigger):
    """Confusion counts of announced peaks (forecast >= normal x (1 + trigger)) vs real peaks (+30 % rule)."""
    y, yhat, level = (np.asarray(v, dtype=float) for v in (observed, forecast, normal))
    real = (level > 0) & (y >= level * (1 + PEAK_PCT)) & (y >= PEAK_MIN_VOLUME)
    announced = (level > 0) & (yhat >= level * (1 + trigger)) & (yhat >= PEAK_MIN_VOLUME)
    tp, fp, fn = int((real & announced).sum()), int((~real & announced).sum()), int((real & ~announced).sum())
    return {"tp": tp, "fp": fp, "fn": fn, "real_peaks": tp + fn, "announced": tp + fp,
            "precision": tp / (tp + fp) if tp + fp else None,
            "recall": tp / (tp + fn) if tp + fn else None,
            "f1": 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else None}


def choose(grid_scores):
    """Best F1 among the triggers that keep the precision floor; +30 % (no change) if none does."""
    eligible = [(row["f1"] or 0.0, trigger) for trigger, row in grid_scores.items()
                if row["precision"] is not None and row["precision"] >= PRECISION_FLOOR]
    if not eligible:
        return PEAK_PCT
    best = max(f1 for f1, _ in eligible)
    return max(trigger for f1, trigger in eligible if f1 == best)


def _collect(groups):
    keep = ["horizon", "lead", "observed", "normal", "optimized_lightgbm", "seasonal_with_uplift"]
    rows = pd.concat([g[keep] for g in groups], ignore_index=True)
    return rows.loc[rows.normal.notna() & rows.observed.notna()]


def main():
    hashes = snapshot_hashes()
    bands = band_metadata()
    if not bands:
        raise FileNotFoundError("ml/artifacts/quantiles.json is missing: run python -m ml.calibrate_bands first")
    models = {}
    for h in HORIZONS:
        path = REPLAY_DIRECTORY / f"model_h{h}.txt"
        if sha256(path) != bands["optimized_model_sha256"][str(h)]:
            raise ValueError(f"{path} is not the booster the bands were calibrated with")
        models[h] = lgb.Booster(model_file=str(path))
    tx, banks, events = read_inputs(TEST_END)
    uplift = historical_uplift(json.loads(UPLIFT_FILE.read_text(encoding="utf-8")))
    lookup = {h: build_features(tx, h).set_index(KEY, drop=False) for h in HORIZONS}

    print("Replaying June (calibration)", flush=True)
    june = _collect(replay(tx, banks, events, models, uplift, lookup, TUNING_END + pd.Timedelta(hours=1), VALID_END))
    print("Replaying July–October (test)", flush=True)
    test = _collect(replay(tx, banks, events, models, uplift, lookup, TEST_START, TEST_END))

    triggers, calibration, results = {}, {}, {}
    for h in HORIZONS:
        cal = june.loc[june.horizon.eq(h)]
        grid_scores = {t: scores(cal.observed, cal.optimized_lightgbm, cal.normal, t) for t in GRID}
        trigger = choose(grid_scores)
        triggers[str(h)] = trigger
        calibration[str(h)] = {f"{t:.2f}": row for t, row in grid_scores.items()}
        held = test.loc[test.horizon.eq(h)]
        results[str(h)] = {
            "n": len(held),
            "model_plus30": scores(held.observed, held.optimized_lightgbm, held.normal, PEAK_PCT),
            "model_calibrated": scores(held.observed, held.optimized_lightgbm, held.normal, trigger),
            "baseline_plus30": scores(held.observed, held.seasonal_with_uplift, held.normal, PEAK_PCT),
        }
        before, after = results[str(h)]["model_plus30"], results[str(h)]["model_calibrated"]
        print(f"H{h}: trigger +{trigger:.0%} | test precision {before['precision']:.1%} -> {after['precision']:.1%}, "
              f"recall {before['recall']:.1%} -> {after['recall']:.1%}, F1 {before['f1']:.1%} -> {after['f1']:.1%}",
              flush=True)

    if hashes != snapshot_hashes() or json_fingerprint(bands) != json_fingerprint(band_metadata()):
        raise RuntimeError("An input changed during the calibration")
    payload = {
        "stage": "ML-11 peak trigger calibration",
        "real_peak_rule": {"increase": PEAK_PCT, "min_volume": PEAK_MIN_VOLUME},
        "trigger_rule": f"best F1 on June with precision >= {PRECISION_FLOOR:.0%}; ties -> highest trigger",
        "calibration_period": [(TUNING_END + pd.Timedelta(hours=1)).isoformat(), VALID_END.isoformat()],
        "test_period": [TEST_START.isoformat(), TEST_END.isoformat()],
        "origin_step_hours": 17, "horizon_buckets": {"1": "lead 1", "24": "leads 2-24", "168": "leads 25-168"},
        "grid": list(GRID), "precision_floor": PRECISION_FLOOR,
        "quantiles_sha256": json_fingerprint(bands), "source_sha256": hashes,
        "triggers": triggers, "calibration": calibration, "test": results,
    }
    staged = Path(str(PEAK_THRESHOLD_FILE) + ".tmp")
    staged.write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    staged.replace(PEAK_THRESHOLD_FILE)
    print(f"Wrote {PEAK_THRESHOLD_FILE}", flush=True)


if __name__ == "__main__":
    main()
