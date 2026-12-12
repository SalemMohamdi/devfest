"""Load the saved CatBoost + LightGBM quantile models and produce calibrated estimates (team model).

Copied from the team's `app/model_runtime.py` (preparing-integration branch, 0d8c1ec), keeping only what a
forecast needs: `scale`, `model_inputs`, `postprocess` and `ForecastModel.predictions` are unchanged. Removed:
the SHAP explanations, the approved/amount side models and the training loss (not used to serve forecasts).

The served forecast is the RELEASED ENSEMBLE: catboost_weight x CatBoost + (1 - catboost_weight) x LightGBM
quantiles (weight read from each horizon's manifest.json, 0.1 in the release), then the per bank x channel
calibration offsets (conformalized quantile regression, artifacts/calibration.json).
"""
import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from catboost import CatBoostRegressor

from ml_catboost.features import CATEGORICALS, feature_columns

QUANTILES = (.10, .50, .90, .99)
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


def postprocess(quantiles, closed, interval_offset=0.0, tail_offset=0.0):
    adjusted = np.maximum(0, np.sort(quantiles, axis=1))
    adjusted[:, 0] = np.clip(adjusted[:, 0] - interval_offset, 0, adjusted[:, 1])
    adjusted[:, 2] = np.maximum(adjusted[:, 1], adjusted[:, 2] + interval_offset)
    adjusted[:, 3] = np.maximum(adjusted[:, 2], adjusted[:, 3] + tail_offset)
    adjusted[np.asarray(closed, dtype=bool)] = 0
    return adjusted


class ForecastModel:
    """One horizon (1, 24 or 168 h): CatBoost multi-quantile + 4 LightGBM quantile models, blended."""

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

    def predictions(self, frame):
        """(n, 4) array of P10, P50, P90, P99 in tx/hour, calibrated; 0 when the channel is closed."""
        cat = model_inputs(frame, self.horizon)
        lgbm = model_inputs(frame, self.horizon, self.levels)
        magnitude = scale(frame)[:, None]
        primary = self.catboost.predict(cat, thread_count=2) * magnitude
        secondary = np.column_stack([model.predict(lgbm, num_threads=2) for model in self.lightgbm]) * magnitude
        blended = self.blend * primary + (1 - self.blend) * secondary
        offsets = np.asarray([self.offsets.get((bank, channel), (0., 0.))
                              for bank, channel in zip(frame.bank_id, frame.channel)]) * magnitude
        return postprocess(blended, frame.is_closed, offsets[:, 0], offsets[:, 1])
