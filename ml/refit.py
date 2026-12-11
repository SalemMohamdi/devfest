"""Refit the selected recipes through the demo cutoff and publish the local ML-9 bundle."""

import argparse
import json
import os
from time import perf_counter

import lightgbm as lgb
import numpy as np
import pandas as pd

from ml.bands import BAND_FILE
from ml.clean import sha256
from ml.config import ARTIFACTS, HORIZONS, HISTORY_END, KEY, RAW
from ml.events import declared_event_mask
from ml.features import add_context, add_trends, build_features, relative_target, to_volume
from ml.loss_backtest import CANDIDATES, OUTPUT as LOSS_OUTPUT, settings_for
from ml.selection import METRICS_FILE, json_fingerprint
from ml.train import read_inputs, snapshot_hashes
from ml.tune import OUTPUT as TUNING_OUTPUT
from ml.uplift import UPLIFT_FILE, learn_uplift


STAGING = ARTIFACTS / "tmp" / "ml9"
EXPERIMENT = LOSS_OUTPUT.parent / "final_optimization"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, payload):
    staged = path.with_suffix(".tmp")
    staged.write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                      encoding="utf-8", newline="\n")
    staged.replace(path)


def training_recipe(horizon, metrics):
    saved = metrics.get("release", {}).get("models", {}).get(str(horizon))
    if saved is not None:
        return saved["recipe"]
    phase2 = read_json(TUNING_OUTPUT / f"metrics_h{horizon}.json")
    phase3 = read_json(LOSS_OUTPUT / f"metrics_h{horizon}.json")
    final = read_json(EXPERIMENT / f"h{horizon}.json")
    band = read_json(BAND_FILE)
    snapshot = metrics["source_sha256"]
    if any(record.get("source_sha256") != snapshot for record in (phase2, phase3, final, band)):
        raise ValueError(f"Selection and experiment snapshots disagree for H{horizon}")
    path = EXPERIMENT / f"model_h{horizon}.txt"
    if sha256(path) != band["optimized_model_sha256"][str(horizon)]:
        raise ValueError(f"The selected H{horizon} booster does not match the evaluated artifact")
    reference = lgb.Booster(model_file=str(path))
    if final["selected"] == "phase3":
        candidate = phase3["validation_winner"]
    elif final["selected"] == "reference":
        candidate = "l2" if phase2["current_parameters"]["objective"] == "regression" else "l1"
    else:
        raise ValueError(f"No frozen ML-9 recipe for {final['selected']} at H{horizon}")
    parameter_key = "best_parameters" if phase3["reference_model"] == "challenger" else "current_parameters"
    return {"objective": candidate, "parameters": phase2[parameter_key],
            "iterations": reference.current_iteration(), "columns": reference.feature_name(),
            "benchmark_sha256": sha256(path), "weighting": "1 + seasonal normal, normalized to mean one"}


def refit(horizon):
    start = perf_counter()
    hashes = snapshot_hashes()
    metrics = read_json(METRICS_FILE)
    if metrics["source_sha256"] != hashes:
        raise ValueError("Refit inputs differ from the ML-8 source snapshot")
    recipe = training_recipe(horizon, metrics)
    tx, banks, events = read_inputs(HISTORY_END)
    grid = build_features(tx, horizon)
    observed = tx.set_index(KEY).reindex(pd.MultiIndex.from_frame(grid[KEY]))
    eligible = grid.normal.notna() & observed.tx_count.notna().to_numpy() & observed.train_target_ok.to_numpy()
    rows = grid.loc[eligible].copy()
    rows["tx_count"] = observed.tx_count.to_numpy()[eligible]
    declared = declared_event_mask(events, rows[KEY], rows.ts)
    rows = rows.loc[~declared]
    features = add_trends(add_context(rows, events, banks, rows.ts - pd.Timedelta(hours=horizon), horizon))
    weights = 1 + features.normal
    training = lgb.Dataset(features[recipe["columns"]], label=relative_target(features.tx_count, features.normal),
                           weight=weights / weights.mean())
    candidate = next(c for c in CANDIDATES if c.name == recipe["objective"])
    model = lgb.train(settings_for(candidate, recipe["parameters"]), training, num_boost_round=recipe["iterations"])
    if model.current_iteration() != recipe["iterations"] or features.ts.max() > HISTORY_END:
        raise RuntimeError(f"Unexpected refit stopping point for H{horizon}")
    target = STAGING / f"model_h{horizon}.txt"
    model.save_model(str(target))
    restored = lgb.Booster(model_file=str(target))
    sample = features.iloc[::max(1, len(features) // 128)]
    for booster in (model, restored):
        values = to_volume(booster.predict(sample[recipe["columns"]], num_threads=2), sample.normal)
        if booster is model:
            control = values
        else:
            np.testing.assert_array_equal(values, control)
    if hashes != snapshot_hashes():
        raise RuntimeError("Inputs changed during final refit")
    payload = {"recipe": recipe, "sha256": sha256(target), "horizon": horizon,
               "training_rows": len(features), "last_training_target": features.ts.max().isoformat(),
               "source_sha256": hashes, "seconds": round(perf_counter() - start, 2)}
    write_json(STAGING / f"refit_h{horizon}.json", payload)
    print(f"H{horizon} {len(features):,} rows, {recipe['iterations']} rounds, {payload['seconds']}s", flush=True)


def publish():
    metrics = read_json(METRICS_FILE)
    bands = read_json(BAND_FILE)
    uplift = read_json(UPLIFT_FILE)
    hashes = snapshot_hashes()
    band_hash = json_fingerprint(bands)
    if metrics.get("serving_selection", {}).get("quantiles_sha256") != band_hash:
        raise ValueError("The frozen bands differ from the ML-8 evaluation")
    models = {str(h): read_json(STAGING / f"refit_h{h}.json") for h in HORIZONS}
    for h in HORIZONS:
        model = models[str(h)]
        if (model["source_sha256"] != hashes or sha256(STAGING / f"model_h{h}.txt") != model["sha256"]
                or pd.Timestamp(model["last_training_target"]) > HISTORY_END):
            raise ValueError(f"H{h} is incompatible with this release")
    tx, _, events = read_inputs(HISTORY_END)
    categories = sorted(pd.read_csv(RAW / "declared_events.csv").event_type.unique())
    final_uplift = learn_uplift(tx, events, categories, HISTORY_END)
    final_uplift["source_sha256"] = hashes
    # Keep the historical table for replays predating the final training cutoff.
    uplift["release"] = final_uplift
    release = {
        "trained_through": HISTORY_END.isoformat(), "lightgbm_version": lgb.__version__, "models": models,
        "uplift_sha256": json_fingerprint(final_uplift), "quantiles_sha256": band_hash,
        "band_method": "Transferred from the out-of-sample June calibration of the pre-refit pipeline",
        "historical_metrics": "ML-8 only; final models were not scored on training observations",
    }
    for h in HORIZONS:
        source = STAGING / f"model_h{h}.txt"
        temporary = ARTIFACTS / f"model_h{h}.tmp"
        temporary.write_bytes(source.read_bytes())
        os.replace(temporary, ARTIFACTS / f"model_h{h}.txt")
    write_json(UPLIFT_FILE, uplift)
    write_json(METRICS_FILE, {**metrics, "release": release})
    print(f"Published 3 boosters, {final_uplift['n_events']} approved declarations; cutoff {HISTORY_END.isoformat()}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--horizon", type=int, choices=HORIZONS)
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    STAGING.mkdir(parents=True, exist_ok=True)
    if args.publish:
        publish()
    elif args.horizon:
        refit(args.horizon)
    else:
        for horizon in HORIZONS:
            refit(horizon)
        publish()


if __name__ == "__main__":
    main()
