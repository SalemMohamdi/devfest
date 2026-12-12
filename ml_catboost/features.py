"""Feature definitions of the CatBoost ensemble (team model).

Copied unchanged from the team's `app/features.py` (preparing-integration branch, 0d8c1ec), except the imports.
"""

import warnings
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ml_catboost.events import CHANNELS, EVENT_FEATURES, HOUR_NS, ZONE, local_times

HORIZONS = (1, 24, 168)
LAGS = {1: (1, 2, 3, 24, 48, 168), 24: (24, 48, 72, 168, 336), 168: (168, 336, 504, 672)}
WINDOWS = {1: (6, 24, 168), 24: (168, 672), 168: (336, 672)}
MONTH_OFFSETS = (1, 2, 3, 12)
HISTORY_END = pd.Timestamp("2026-10-31 23:00", tz=ZONE)
NOVEMBER = pd.date_range("2026-11-01", "2026-12-01", inclusive="left", freq="h", tz=ZONE)
CATEGORICALS = (
    "bank_id", "channel", "bank_type", "primary_regions", "hour_cat", "weekday_cat",
    "dominant_cal_category", "dominant_dec_type",
)
BANK_FIELDS = (
    "market_share", "annual_growth_rate", "capacity_tx_per_hour", "weight_Centre", "weight_Ouest",
    "weight_Est", "weight_Sud",
)
TIME_FIELDS = (
    "hour", "weekday", "monthday", "month", "quarter", "week_of_month", "weekday_in_month",
    "business_day_position", "is_weekend", "is_month_start", "is_month_end", "days_to_month_end",
    "hours_since_launch", "history_day", "annual_growth_index", "sin_day", "cos_day", "sin_week", "cos_week",
    "sin_year", "cos_year",
)
META = ("forecast_origin", "is_active", "is_closed", "baseline_naive_tx", "reference_tx", "reference_decline_rate",
        "pending_whatif", "has_proposed_event", "active_event", "driver_cal_id", "driver_dec_id", "legal_holiday")


def feature_columns(horizon):
    return list(dict.fromkeys([
        *CATEGORICALS, *BANK_FIELDS, "channel_share", *TIME_FIELDS,
        *(f"tx_lag_{lag}" for lag in LAGS[horizon]),
        *(f"tx_{stat}_{window}" for window in WINDOWS[horizon] for stat in ("mean", "std", "p90")),
        "decline_rate_at_origin", "same_slot_past4_median", "same_slot_past4_mean",
        "same_slot_past4_std", "same_slot_last", "same_slot_count", "same_weekday_hour_6wk_median",
        "same_daytype_hour_median", "same_daytype_hour_mean", "same_calendar_date_last_month",
        "relative_volume_at_origin", "relative_volume_last6h", "relative_volume_last24h",
        "bank_relative_volume_at_origin", "bank_relative_volume_last6h",
        *(f"comparable_weekday_month_{n}" for n in MONTH_OFFSETS),
        "comparable_weekday_mean", "comparable_weekday_count", *EVENT_FEATURES,
    ]))


def comparable_weekday(targets, months_ago):
    """Same ordinal weekday and local hour in an earlier month."""
    local = targets.tz_localize(None)
    first = (local.to_period("M") - months_ago).to_timestamp()
    offset = (local.dayofweek - first.dayofweek) % 7 + ((local.day - 1) // 7) * 7
    matched = first + pd.to_timedelta(offset, unit="D") + pd.to_timedelta(local.hour, unit="h")
    return matched.where(offset < first.days_in_month).tz_localize(ZONE)


def previous_month_date(targets):
    local = targets.tz_localize(None)
    previous = local - pd.DateOffset(months=1)
    return previous.where(previous.day == local.day).tz_localize(ZONE)


def available_source(desired, cutoff, *, weekly_substitute=False):
    """Mask unavailable hours, or find the latest past week with the same local slot."""
    if weekly_substitute:
        distance = np.maximum(0, (desired.asi8 - cutoff.asi8) // HOUR_NS)
        weeks = (distance + 167) // 168
        desired = desired - pd.to_timedelta(weeks * 168, unit="h")
    return desired.where(desired <= cutoff)


def slot_statistics(matrix):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return np.nanmean(matrix, axis=1), np.nanmedian(matrix, axis=1), np.nanstd(matrix, axis=1)


@dataclass
class SeriesHistory:
    index: pd.DatetimeIndex
    tx: pd.Series
    decline: pd.Series

    @classmethod
    def from_frame(cls, frame):
        index = local_times(frame.timestamp_hour)
        tx = pd.Series(frame.tx_count.to_numpy(dtype=float, na_value=np.nan), index=index)
        declines = frame.declined_count.to_numpy(dtype=float, na_value=np.nan)
        rate = pd.Series(np.divide(declines, tx, out=np.full(len(tx), np.nan), where=tx > 0), index=index)
        return cls(index, tx, rate)

    def take(self, source, values=None):
        series = self.tx if values is None else values
        return series.reindex(source).to_numpy(dtype=np.float32)

    def same_daytype_slots(self, targets, cutoff, days):
        day_ns = 24 * HOUR_NS
        distance = (targets.asi8 - cutoff.asi8 + day_ns - 1) // day_ns
        elapsed = np.maximum(1, distance)[:, None] + np.arange(days)
        weekdays = targets.dayofweek.to_numpy()[:, None]
        past_weekdays = (weekdays - elapsed) % 7
        same_type = np.isin(weekdays, [4, 5]) == np.isin(past_weekdays, [4, 5])
        positions = ((targets.asi8 - self.index[0].value) // HOUR_NS)[:, None] - 24 * elapsed
        available = same_type & (positions >= 0) & (positions < len(self.index))
        values = self.tx.to_numpy()[np.clip(positions, 0, len(self.index) - 1)]
        return np.where(available, values, np.nan)


def series_static_features(targets, series, bank, channel, horizon, observed_until=None):
    origin = targets - pd.Timedelta(hours=horizon)
    cutoff = origin if observed_until is None else origin.where(origin <= observed_until, observed_until)
    hour, weekday = targets.hour.to_numpy(), targets.dayofweek.to_numpy()
    day = targets.day.to_numpy()
    first_weekday = (weekday - (day - 1)) % 7
    sunday_offset = (first_weekday + 1) % 7
    weekly_hour = weekday * 24 + hour
    history_day = (targets - pd.Timestamp("2025-01-01", tz=ZONE)).total_seconds() / 86400
    launch = pd.Timestamp(bank[f"launch_{channel}"])
    weekend = (weekday == 4) | (weekday == 5)
    frame = {
        "timestamp_hour": targets, "forecast_origin": origin,
        "bank_id": bank["bank_id"], "channel": channel,
        "bank_type": bank["bank_type"], "primary_regions": bank["primary_regions"],
        "hour_cat": hour.astype(str), "weekday_cat": weekday.astype(str),
        "hour": hour, "weekday": weekday, "monthday": day, "month": targets.month,
        "quarter": targets.quarter, "week_of_month": 1 + (day - 1 + sunday_offset) // 7,
        "weekday_in_month": 1 + (day - 1) // 7,
        "business_day_position": (weekday + 1) % 7,
        "is_weekend": weekend, "is_month_start": day <= 5, "is_month_end": targets.days_in_month - day < 5,
        "days_to_month_end": targets.days_in_month - day,
        "hours_since_launch": np.maximum(0, (targets - launch).total_seconds() / 3600),
        "history_day": history_day, "annual_growth_index": (1 + bank["annual_growth_rate"]) ** (history_day / 365.25),
        "sin_day": np.sin(2 * np.pi * hour / 24), "cos_day": np.cos(2 * np.pi * hour / 24),
        "sin_week": np.sin(2 * np.pi * weekly_hour / 168), "cos_week": np.cos(2 * np.pi * weekly_hour / 168),
        "sin_year": np.sin(2 * np.pi * targets.dayofyear / 365.25),
        "cos_year": np.cos(2 * np.pi * targets.dayofyear / 365.25),
        "is_active": targets >= launch, "channel_share": bank[f"share_{channel}"],
        **{name: bank[name] for name in BANK_FIELDS},
    }
    for lag in LAGS[horizon]:
        source = available_source(targets - pd.Timedelta(hours=lag), cutoff, weekly_substitute=True)
        frame[f"tx_lag_{lag}"] = series.take(source)
    rolling_end = available_source(origin, cutoff, weekly_substitute=True)
    for window in WINDOWS[horizon]:
        rolling = series.tx.rolling(window, min_periods=max(2, window // 4))
        for name, statistic in (("mean", rolling.mean()), ("std", rolling.std()), ("p90", rolling.quantile(.90))):
            frame[f"tx_{name}_{window}"] = series.take(rolling_end, statistic)
    frame["decline_rate_at_origin"] = series.take(rolling_end, series.decline)

    source = available_source(targets - pd.Timedelta(hours=168), cutoff, weekly_substitute=True)
    weeks = [source - pd.Timedelta(hours=168 * offset) for offset in range(4)]
    previous = np.column_stack([series.take(slot) for slot in weeks])
    mean, median, std = slot_statistics(previous)
    frame["same_slot_past4_mean"], frame["same_slot_past4_median"], frame["same_slot_past4_std"] = mean, median, std
    frame["same_slot_last"] = previous[:, 0]
    frame["same_slot_count"] = np.isfinite(previous).sum(axis=1)
    frame["reference_tx"] = median
    latest_6_weeks = np.column_stack([previous, *[
        series.take(source - pd.Timedelta(hours=168 * offset)) for offset in (4, 5)
    ]])
    frame["same_weekday_hour_6wk_median"] = slot_statistics(latest_6_weeks)[1]
    cohort = series.same_daytype_slots(targets, cutoff, 28)
    mean, typical, _ = slot_statistics(cohort)
    frame["same_daytype_hour_median"] = typical
    frame["same_daytype_hour_mean"] = mean
    frame["same_calendar_date_last_month"] = series.take(available_source(previous_month_date(targets), cutoff))

    history_cohort = series.same_daytype_slots(series.index, series.index, 28)
    past_typical = slot_statistics(history_cohort)[1]
    relative = series.tx.div(pd.Series(past_typical, index=series.index).where(past_typical > 0)).clip(0, 4)
    frame["relative_volume_at_origin"] = series.take(rolling_end, relative)
    frame["relative_volume_last6h"] = series.take(rolling_end, relative.rolling(6, min_periods=2).median())
    frame["relative_volume_last24h"] = series.take(rolling_end, relative.rolling(24, min_periods=6).median())
    _, reference_decline, _ = slot_statistics(np.column_stack([series.take(slot, series.decline) for slot in weeks]))
    frame["reference_decline_rate"] = reference_decline
    fallback = series.take(available_source(targets - pd.Timedelta(hours=24), cutoff))
    frame["baseline_naive_tx"] = np.where(np.isfinite(previous[:, 0]), previous[:, 0],
                                          np.where(np.isfinite(fallback), fallback, median))
    analogues = []
    for months in MONTH_OFFSETS:
        analogue = series.take(available_source(comparable_weekday(targets, months), cutoff))
        frame[f"comparable_weekday_month_{months}"] = analogue
        analogues.append(analogue)
    analogue_matrix = np.column_stack(analogues)
    frame["comparable_weekday_mean"] = slot_statistics(analogue_matrix)[0]
    frame["comparable_weekday_count"] = np.isfinite(analogue_matrix).sum(axis=1)
    result = pd.DataFrame(frame)
    numbers = result.select_dtypes(include="number").columns
    result[numbers] = result[numbers].astype("float32")
    return result


def static_features(history, targets, banks, horizon, *, observed_until=None):
    targets = local_times(targets)
    meta = banks.set_index("bank_id", drop=False).to_dict("index")
    groups = history.sort_values("timestamp_hour").groupby(["bank_id", "channel"], sort=True, observed=True)
    frame = pd.concat([
        series_static_features(targets, SeriesHistory.from_frame(group), meta[bank_id], channel, horizon, observed_until)
        for (bank_id, channel), group in groups
    ], ignore_index=True)
    bank_context = frame.groupby(["bank_id", "timestamp_hour"], observed=True)
    for feature in ("relative_volume_at_origin", "relative_volume_last6h"):
        frame[f"bank_{feature}"] = bank_context[feature].transform("median").astype("float32")
    return frame


def attach_events(frame, timeline, *, pending=(), overrides=()):
    parts = []
    for (bank, channel), group in frame.groupby(["bank_id", "channel"], sort=False, observed=True):
        target, origin = local_times(group.timestamp_hour), local_times(group.forecast_origin)
        events = timeline.features(target, origin, bank, channel, pending=pending, overrides=overrides)
        part = pd.concat([group.reset_index(drop=True), events], axis=1)
        part["is_closed"] = ~part["is_active"] | (
            (channel == "GUICHET") & (part["is_weekend"] | part["legal_holiday"] | part.hour.lt(7) | part.hour.gt(17))
        )
        parts.append(part)
    return pd.concat(parts, ignore_index=True)
