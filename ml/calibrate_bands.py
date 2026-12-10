"""Calibrate June log-volume residuals and verify coverage on July–October."""

import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

from ml.bands import BAND_FILE, bounds
from ml.clean import sha256
from ml.config import BAND_QUANTILES, FORECAST_DECIMALS, HORIZONS, KEY, MODELS, TEST_END, TEST_START, TUNING_END, VALID_END
from ml.evaluate import _baseline_block
from ml.features import add_context, add_trends, build_features, to_volume
from ml.predict import MODEL_DIRECTORY
from ml.selection import json_fingerprint
from ml.train import read_inputs, snapshot_hashes
from ml.uplift import UPLIFT_FILE, declared_factors, historical_uplift


def replay(tx, banks, events, models, uplift, lookup, start, end):
    step = pd.Timedelta(hours=17)
    origins = pd.date_range(start - pd.Timedelta(hours=1), end - pd.Timedelta(hours=168), freq=step)
    observed = tx.set_index(KEY).tx_count
    stride = 168 // 17 + 1
    for offset in range(stride):
        batch = origins[offset::stride]
        if batch.empty:
            continue
        points = pd.MultiIndex.from_product(
            [batch, range(1, 169), banks.bank_id, tx.channel.unique()],
            names=["as_of", "lead", "bank_id", "channel"],
        ).to_frame(index=False)
        points["ts"] = points.as_of + pd.to_timedelta(points.lead, unit="h")
        keys = pd.MultiIndex.from_frame(points[KEY])
        points["observed"] = observed.reindex(keys).to_numpy()
        for first, last, horizon in MODELS.values():
            group = points.loc[points.lead.between(first, last)].dropna(subset=["observed"]).reset_index(drop=True)
            grid = lookup[horizon].reindex(pd.MultiIndex.from_frame(group[KEY])).reset_index(drop=True)
            context = add_trends(add_context(grid, events, banks, group.as_of, horizon))
            baseline = context.lag_168.fillna(context.lag_336).fillna(context.lag_504)
            normal = context.normal.copy()
            if baseline.isna().any():
                missing = group.loc[baseline.isna()]
                fallback = _baseline_block(tx, banks, pd.DatetimeIndex(missing.as_of.unique()))
                fallback = fallback.set_index(["as_of", *KEY]).reindex(pd.MultiIndex.from_frame(missing[["as_of", *KEY]]))
                baseline.loc[missing.index] = fallback.baseline.to_numpy()
                normal.loc[missing.index] = normal.loc[missing.index].fillna(
                    pd.Series(fallback.normal.to_numpy(), index=missing.index)
                )
            group["normal"] = normal
            group["seasonal_naive"] = baseline
            factor = declared_factors(group, events, group.as_of, uplift).factor
            group["declared_effect"] = factor.ne(1)
            group["seasonal_with_uplift"] = (baseline * factor).round(FORECAST_DECIMALS)
            model = models[horizon]
            central = to_volume(model.predict(context[model.feature_name()], num_threads=2), context.normal)
            group["optimized_lightgbm"] = np.round(np.where(np.isfinite(central), central, baseline) * factor,
                                                   FORECAST_DECIMALS)
            group["uncertainty"] = context.event_uncertainty
            group["horizon"] = horizon
            yield group


def main():
    hashes = snapshot_hashes()
    tx, banks, events = read_inputs(TEST_END)
    models = {h: lgb.Booster(model_file=str(MODEL_DIRECTORY / f"model_h{h}.txt")) for h in HORIZONS}
    uplift = historical_uplift(json.loads(UPLIFT_FILE.read_text(encoding="utf-8")))
    uplift_hash = json_fingerprint(uplift)
    if uplift["source_sha256"] != hashes:
        raise ValueError("The declared-effect table uses a different data snapshot")
    lookup = {h: build_features(tx, h).set_index(KEY, drop=False) for h in HORIZONS}
    print("Replaying June calibration", flush=True)
    june = pd.concat(replay(tx, banks, events, models, uplift, lookup,
                            TUNING_END + pd.Timedelta(hours=1), VALID_END), ignore_index=True)
    engines = {}
    for engine in ("seasonal_naive", "seasonal_with_uplift", "optimized_lightgbm"):
        residuals = june.assign(residual=np.log1p(june.observed) - np.log1p(june[engine]))
        cells = {}
        for (horizon, channel), group in residuals.groupby(["horizon", "channel"], observed=True):
            q10, q90 = np.quantile(group.residual, BAND_QUANTILES)
            cells.setdefault(str(horizon), {})[channel] = {
                "q10": float(q10), "q90": float(q90), "n_calibration": len(group)}
        engines[engine] = cells
    print("Checking July–October coverage", flush=True)
    records, affected_records = [], []
    terminal = []
    for points in replay(tx, banks, events, models, uplift, lookup, TEST_START, TEST_END):
        end_points = points.loc[points.lead.eq(points.horizon)]
        terminal.append(end_points.assign(baseline_error=(end_points.observed - end_points.seasonal_with_uplift).abs(),
                                         model_error=(end_points.observed - end_points.optimized_lightgbm).abs()))
        for engine, cells in engines.items():
            lower, upper = bounds(points[engine], points.lead, points.channel, cells, points.uncertainty)
            if engine != "seasonal_naive":
                lower, upper = np.round(lower, FORECAST_DECIMALS), np.round(upper, FORECAST_DECIMALS)
            covered = (points.observed >= lower) & (points.observed <= upper)
            rows = points.assign(covered=covered).groupby(["horizon", "channel"], observed=True).covered.agg(["sum", "size"])
            records.append(rows.reset_index().assign(engine=engine))
            affected = points.loc[points.declared_effect].assign(covered=covered[points.declared_effect])
            affected_counts = affected.groupby("horizon", observed=True).covered.agg(["sum", "size"])
            affected_records.append(affected_counts.reset_index().assign(engine=engine))
    counts = pd.concat(records).groupby(["engine", "horizon", "channel"], observed=True)[["sum", "size"]].sum()
    for (engine, horizon, channel), row in counts.iterrows():
        engines[engine][str(horizon)][channel].update(
            n_test=int(row["size"]), coverage=float(row["sum"] / row["size"]))
    summary = counts.groupby(["engine", "horizon"]).sum()
    affected = pd.concat(affected_records).groupby(["engine", "horizon"])[["sum", "size"]].sum()
    print(summary.eval("sum / size").to_string(), flush=True)
    print("Coverage on hours affected by ML-6:", affected.eval("sum / size").to_string(), flush=True)
    terminal_rows = pd.concat(terminal)
    score = terminal_rows.groupby("horizon")[["observed", "baseline_error", "model_error"]].sum()
    terminal_wape = score[["baseline_error", "model_error"]].div(score.observed, axis=0)
    print(terminal_wape.to_string(), flush=True)
    if hashes != snapshot_hashes() or uplift_hash != json_fingerprint(
        historical_uplift(json.loads(UPLIFT_FILE.read_text(encoding="utf-8")))
    ):
        raise RuntimeError("Input snapshot changed")
    payload = {"calibrated_through": VALID_END.isoformat(), "residual": "log1p_observed_minus_log1p_forecast",
               "quantile_levels": list(BAND_QUANTILES), "origin_step_hours": 17, "source_sha256": hashes,
               "uplift_sha256": uplift_hash,
               "optimized_model_sha256": {str(h): sha256(MODEL_DIRECTORY / f"model_h{h}.txt") for h in HORIZONS},
               "engines": engines,
               "coverage_affected": [
                   {"engine": engine, "horizon": int(horizon), "n_test": int(row["size"]),
                    "coverage": float(row["sum"] / row["size"])}
                   for (engine, horizon), row in affected.iterrows() if row["size"]
               ],
               "terminal_wape": {str(h): {"seasonal_with_uplift": float(row.baseline_error),
                                          "optimized_lightgbm": float(row.model_error)}
                                 for h, row in terminal_wape.iterrows()}}
    staged = Path(str(BAND_FILE) + ".tmp")
    staged.write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    staged.replace(BAND_FILE)


if __name__ == "__main__":
    main()
