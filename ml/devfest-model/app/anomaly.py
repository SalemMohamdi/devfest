"""Classify observed positive deviations against a published forecast."""

from dataclasses import dataclass
from datetime import timedelta
from itertools import repeat
from math import isfinite, nan

import numpy as np
import pandas as pd

from app.model_runtime import KEY

LEVELS = {"NORMAL": 0, "WARNING": 1, "HIGH": 2, "CRITICAL": 3}
STREAM = ["bank_id", "channel", "horizon_hours"]
BANK_UTILIZATION = "bank_utilization_pct"


@dataclass(frozen=True)
class AnomalyPolicy:
    recent_quantile: int
    recent_volume_multiplier: float
    forecast_excess_pct: float
    same_hour_multiplier: float | None
    recent_volume_override: float | None = None
    bank_utilization_threshold_pct: float = 0.0
    bank_utilization_weight: float = 0.0

    @property
    def recent_volume_column(self):
        return f"recent_volume_p{self.recent_quantile}"


def volume_ratio(numerator, reference):
    return np.divide(numerator, reference, out=np.full_like(reference, np.nan, dtype=float),
                     where=np.isfinite(reference) & (reference > 0))


def bank_volume_adjustment(bank_utilization_pct, policy):
    if not policy.bank_utilization_weight or bank_utilization_pct is None:
        return 0.0
    excess = np.maximum(0, bank_utilization_pct / 100 - policy.bank_utilization_threshold_pct / 100)
    return policy.bank_utilization_weight * np.where(np.isfinite(excess), excess, 0)


def contextual_warning(deviation_pct, recent_ratio, same_hour_ratio, policy, *, bank_utilization_pct=None):
    adjustment = bank_volume_adjustment(bank_utilization_pct, policy)
    substantial = recent_ratio + adjustment >= policy.recent_volume_multiplier
    supporting_signal = deviation_pct > policy.forecast_excess_pct
    if policy.same_hour_multiplier is not None:
        supporting_signal |= same_hour_ratio > policy.same_hour_multiplier
    if policy.recent_volume_override is not None:
        supporting_signal |= recent_ratio >= policy.recent_volume_override
    return substantial & supporting_signal


def _finite(value):
    return pd.notna(value) and isfinite(value)


def _decision(actual, forecast, p99, residual_std, consecutive_anomalies):
    if not (_finite(actual) and _finite(forecast)):
        return "NORMAL", nan, nan

    residual = actual - forecast
    deviation = (residual / forecast) * 100 if forecast > 0 else nan
    z_score = residual / residual_std if _finite(residual_std) and residual_std > 0 else nan

    if (_finite(p99) and actual > p99) or z_score > 3:
        return "CRITICAL", deviation, z_score
    if deviation > 30 and consecutive_anomalies >= 2:
        return "HIGH", deviation, z_score
    if deviation > 30 or z_score > 2:
        return "WARNING", deviation, z_score
    return "NORMAL", deviation, z_score


def detect_anomaly(actual, forecast, p99, residual_std, consecutive_anomalies):
    """Return the level with the current hour included in the anomaly streak."""
    return _decision(actual, forecast, p99, residual_std, consecutive_anomalies)[0]


def observed_anomaly_rows(forecasts, observed, *, policy=None):
    """Evaluate each bank, channel and horizon in hourly order."""
    frame = forecasts.merge(observed[KEY + ["tx_count"]], on=KEY, validate="many_to_one")
    order = [*STREAM, "timestamp_hour"]
    if frame.duplicated(order).any():
        raise ValueError("Use one forecast per bank, channel, horizon and hour.")
    frame = frame.sort_values(order).reset_index(drop=True)
    if "residual_std" not in frame:
        frame["residual_std"] = nan

    warning_flags = repeat(None)
    if policy is not None:
        actual = frame.tx_count.to_numpy(float)
        p50 = frame.tx_p50.to_numpy(float)
        deviation_pct = 100 * volume_ratio(actual - p50, p50)
        recent_ratio = volume_ratio(actual, frame[policy.recent_volume_column].to_numpy(float))
        same_hour_ratio = volume_ratio(actual, frame.reference_tx.to_numpy(float))
        utilization = frame[BANK_UTILIZATION].to_numpy(float) if BANK_UTILIZATION in frame else None
        warning_flags = contextual_warning(
            deviation_pct, recent_ratio, same_hour_ratio, policy, bank_utilization_pct=utilization,
        )
        warning_flags &= np.isfinite(actual) & np.isfinite(p50)

    levels, streaks, deviations, z_scores = [], [], [], []
    streak = 0
    previous_stream, previous_hour = None, None
    for row, warning in zip(frame.itertuples(index=False), warning_flags):
        stream = (row.bank_id, row.channel, row.horizon_hours)
        if stream != previous_stream or row.timestamp_hour - previous_hour != timedelta(hours=1):
            streak = 0
        level, deviation, z_score = _decision(row.tx_count, row.tx_p50, row.tx_p99, row.residual_std, streak + 1)
        if warning is not None and level != "CRITICAL":
            if not warning:
                level = "NORMAL"
            elif level == "NORMAL":
                level = "WARNING"
        streak = streak + 1 if level != "NORMAL" else 0
        levels.append(level)
        streaks.append(streak)
        deviations.append(deviation)
        z_scores.append(z_score)
        previous_stream, previous_hour = stream, row.timestamp_hour

    return frame.assign(anomaly_level=levels, consecutive_anomalies=streaks,
                        deviation_pct=deviations, residual_z_score=z_scores)
