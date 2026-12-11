"""Load saved CatBoost and LightGBM artifacts and produce calibrated estimates."""

import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from catboost import CatBoostRegressor, Pool

from app.events import EVENT_FEATURES
from app.features import CATEGORICALS, feature_columns

QUANTILES = (.10, .50, .90, .99)
Q_COLUMNS = ("tx_p10", "tx_p50", "tx_p90", "tx_p99")
KEY = ["bank_id", "channel", "timestamp_hour"]


def scale(frame):
    """Normalize large and small series to comparable targets and restore tx/h at inference."""
    seasonal = frame.reference_tx.to_numpy(float)
    comparable = frame.comparable_weekday_mean.to_numpy(float)
    structural = frame.capacity_tx_per_hour.to_numpy(float) * frame.channel_share.to_numpy(float) * .22
    base = np.where(seasonal > 0, seasonal, np.where(comparable > 0, comparable, structural))
    business_slot = frame.same_daytype_hour_median.to_numpy(float)
    return np.maximum(20, np.where(business_slot > 0, .4 * base + .6 * business_slot, base))


def model_inputs(frame, horizon, levels=None):
    data = frame[feature_columns(horizon)].copy()
    for col in CATEGORICALS:
        data[col] = pd.Categorical(data[col], categories=levels[col]) if levels is not None else data[col].astype(str)
    return data


def weighted_quantile_loss(observed, predictions):
    observed = np.asarray(observed, dtype=float)
    residual = observed[:, None] - predictions
    alpha = np.asarray(QUANTILES)
    return float(2 * np.maximum(alpha * residual, (alpha - 1) * residual).mean(axis=1).sum() /
                 max(1, np.abs(observed).sum()))


def postprocess(quantiles, closed, interval_offset=0.0, tail_offset=0.0):
    adjusted = np.maximum(0, np.sort(quantiles, axis=1))
    adjusted[:, 0] = np.clip(adjusted[:, 0] - interval_offset, 0, adjusted[:, 1])
    adjusted[:, 2] = np.maximum(adjusted[:, 1], adjusted[:, 2] + interval_offset)
    adjusted[:, 3] = np.maximum(adjusted[:, 2], adjusted[:, 3] + tail_offset)
    adjusted[np.asarray(closed, dtype=bool)] = 0
    return adjusted


def tree_shap(model, inputs, *, threads=2):
    pool = Pool(inputs, cat_features=list(CATEGORICALS), thread_count=threads)
    return np.asarray(model.get_feature_importance(
        pool, type="ShapValues", shap_calc_type="Approximate", thread_count=threads,
    ))


class ForecastModel:
    def __init__(self, folder, offsets=None):
        path = Path(folder)
        manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
        self.horizon = manifest["horizon"]
        self.blend = manifest["catboost_weight"]
        self.levels = manifest["categorical_levels"]
        self.offsets = dict(offsets or {})
        self.catboost = CatBoostRegressor().load_model(str(path / "transactions.cbm"))
        self.lightgbm = [
            lgb.Booster(model_file=str(path / f"q{int(q * 100):02}.txt")) for q in QUANTILES
        ]
        self.approved = CatBoostRegressor().load_model(str(path / "approved.cbm")) if (path / "approved.cbm").exists() else None
        self.amount = CatBoostRegressor().load_model(str(path / "amount.cbm")) if (path / "amount.cbm").exists() else None

    def predictions(self, frame, *, members=False):
        cat = model_inputs(frame, self.horizon)
        lgbm = model_inputs(frame, self.horizon, self.levels)
        magnitude = scale(frame)[:, None]
        primary = self.catboost.predict(cat, thread_count=2) * magnitude
        secondary = np.column_stack([model.predict(lgbm, num_threads=2) for model in self.lightgbm]) * magnitude
        blended = self.blend * primary + (1 - self.blend) * secondary
        if members:
            return primary, secondary, blended
        offsets = np.asarray([self.offsets.get((bank, channel), (0., 0.))
                              for bank, channel in zip(frame.bank_id, frame.channel)]) * magnitude
        return postprocess(blended, frame.is_closed, offsets[:, 0], offsets[:, 1])

    def serving_result(self, frame, *, explain=True):
        quantiles = self.predictions(frame)
        out = frame[KEY + ["forecast_origin", "baseline_naive_tx", "reference_tx", "active_event"]].copy()
        out["horizon_hours"] = self.horizon
        out[list(Q_COLUMNS)] = quantiles
        inputs = model_inputs(frame, self.horizon)
        magnitude = scale(frame)
        out["approved_p50"] = np.clip(self.approved.predict(inputs, thread_count=2) * magnitude, 0, quantiles[:, 1])
        out["declined_p50"] = quantiles[:, 1] - out.approved_p50
        amount = self.amount.predict(inputs, thread_count=2) * magnitude * 1000
        out["amount_dzd_p50"] = np.where(frame.is_closed, 0, np.maximum(0, amount))
        out["top_event_driver"] = None
        out[["estimated_event_uplift_pct", "uplift_p10_pct", "uplift_p90_pct"]] = np.nan
        if explain:
            self._explain(frame, inputs, quantiles, out)
        return out

    def _explain(self, frame, inputs, quantiles, out):
        eligible = np.flatnonzero(frame.active_event.to_numpy() & ~frame.is_closed.to_numpy())
        columns = [name for name in EVENT_FEATURES if name.startswith(("cal_", "decl_"))]
        positions = inputs.columns.get_indexer(columns)
        for start in range(0, len(eligible), 2048):
            batch = eligible[start:start + 2048]
            sample = frame.iloc[batch]
            values = tree_shap(self.catboost, inputs.iloc[batch])
            contributions = np.where(sample[columns].to_numpy() > 0, np.abs(values[:, 1, positions]), -1)
            top = contributions.argmax(axis=1)
            drivers = [EVENT_FEATURES[columns[index]] for index in top]
            no_events = sample.copy()
            for feature in EVENT_FEATURES:
                if feature in CATEGORICALS:
                    no_events[feature] = "none"
                elif feature.startswith("hours_"):
                    no_events[feature] = 168
                else:
                    no_events[feature] = 0
            reference = self.predictions(no_events)
            denominator = np.maximum(1, reference[:, 1])
            current = quantiles[batch]
            delta = 100 * (current[:, 1] - reference[:, 1]) / denominator
            lower = 100 * (current[:, 0] - reference[:, 2]) / denominator
            upper = 100 * (current[:, 2] - reference[:, 0]) / denominator
            out.iloc[batch, out.columns.get_loc("top_event_driver")] = drivers
            out.iloc[batch, out.columns.get_indexer(
                ["estimated_event_uplift_pct", "uplift_p10_pct", "uplift_p90_pct"]
            )] = np.column_stack([delta, lower, upper])
