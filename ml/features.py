"""Causal hourly features shared by offline backtests and live requests."""
import numpy as np
import pandas as pd

from ml.config import (
    BANKS, BANK_FEATURES, BANK_TYPES, CHANNELS, FEATURE_VERSION, HISTORY_START, KEY,
    NORMAL_LAGS, RECENT_WINDOWS, ROLLING_WINDOWS, algiers_time, algiers_times,
    history_lookback, hourly_lags,
)
from ml.events import EVENT_FEATURES, build_event_matrix

SERIES_KEY = ["bank_id", "channel"]
TIME_COLUMNS = (
    "hour", "day_of_week", "hour_of_week", "is_friday", "is_weekend", "day_of_month",
    "month", "iso_week", "days_to_month_end", "pay_day_offset", "trend_days",
    "hour_sin", "hour_cos", "weekday_sin", "weekday_cos", "is_night", "is_business_hour",
)
ROLL_STATS = ("mean", "std", "median", "max", "count")
CATEGORIES = {
    "bank_id": BANKS, "channel": CHANNELS,
    "bank_channel": tuple(f"{bank}/{channel}" for bank in BANKS for channel in CHANNELS),
    "bank_type": BANK_TYPES,
}


def _roll_columns(min_lag):
    columns = [f"rolling_{stat}_{window}" for window in ROLLING_WINDOWS for stat in ROLL_STATS]
    columns.extend(("last_observed_age_hours", "recent_zero_fraction", "last_known_missing"))
    if min_lag in RECENT_WINDOWS:
        columns.append("recent_vs_week_log_ratio")
    return columns


def feature_columns(min_lag: int) -> list[str]:
    """Model inputs in stable order. The timestamp and normal are auxiliary keys/scale."""
    return [
        "bank_id", "channel", "bank_channel", *TIME_COLUMNS,
        *(f"lag_{lag}" for lag in hourly_lags(min_lag)),
        "log_normal", "normal_obs",
        *_roll_columns(min_lag),
        "bank_type", *BANK_FEATURES, "channel_age_days",
        *EVENT_FEATURES,
    ]


def feature_manifest(features: pd.DataFrame, min_lag: int) -> dict:
    keys = feature_columns(min_lag)
    return {
        "version": FEATURE_VERSION, "min_lag": min_lag, "columns": keys,
        "dtypes": {name: str(features[name].dtype) for name in keys},
        "categories": {key: list(values) for key, values in CATEGORIES.items()},
    }


def _categorical(values, key):
    return pd.Categorical(values, categories=CATEGORIES[key])


def _ordered_history(df):
    grid = df[[*KEY, "tx_count"]].copy()
    grid["ts"] = algiers_times(grid.ts)
    if not grid.ts.eq(grid.ts.dt.floor("h")).all():
        raise ValueError("Feature grid timestamps must align to the hour")
    if not grid.bank_id.isin(BANKS).all() or not grid.channel.isin(CHANNELS).all():
        raise ValueError("Unexpected bank/channel in the feature grid")
    if grid.duplicated(KEY).any():
        raise ValueError("Duplicate hourly feature key")
    grid["bank_id"] = _categorical(grid.bank_id, "bank_id")
    grid["channel"] = _categorical(grid.channel, "channel")
    grid["tx_count"] = pd.to_numeric(grid.tx_count, errors="raise").astype("float64")
    observed = grid.tx_count.dropna()
    if not np.isfinite(observed).all() or observed.lt(0).any():
        raise ValueError("Invalid historical transaction count")
    return grid.sort_values([*SERIES_KEY, "ts"], ignore_index=True)


def _time_columns(ts):
    date = ts.dt
    hours = date.hour
    weekdays = date.day_of_week
    weekend = weekdays.isin([4, 5])
    return {
        "hour": hours.astype("uint8"),
        "day_of_week": weekdays.astype("uint8"),
        "hour_of_week": (weekdays * 24 + hours).astype("uint8"),
        "is_friday": weekdays.eq(4).astype("uint8"),
        "is_weekend": weekend.astype("uint8"),
        "day_of_month": date.day.astype("uint8"),
        "month": date.month.astype("uint8"),
        "iso_week": date.isocalendar().week.astype("uint8"),
        "days_to_month_end": (date.days_in_month - date.day).astype("uint8"),
        "pay_day_offset": (date.day.astype("int16") - 20).astype("int8"),
        "trend_days": (ts - HISTORY_START).dt.days.astype("int32"),
        "hour_sin": np.sin(2 * np.pi * hours / 24).astype("float32"),
        "hour_cos": np.cos(2 * np.pi * hours / 24).astype("float32"),
        "weekday_sin": np.sin(2 * np.pi * weekdays / 7).astype("float32"),
        "weekday_cos": np.cos(2 * np.pi * weekdays / 7).astype("float32"),
        "is_night": hours.lt(7).astype("uint8"),
        "is_business_hour": (~weekend & hours.between(8, 16)).astype("uint8"),
    }


def _window_statistics(values, min_lag):
    anchor = values.shift(min_lag)
    result = {}
    for window in ROLLING_WINDOWS:
        rolling = anchor.rolling(window, min_periods=1)
        maximum = rolling.max()
        result[f"rolling_mean_{window}"] = rolling.mean()
        # Long rolling accumulations can leave a tiny residual in a constant window.
        result[f"rolling_std_{window}"] = rolling.std(ddof=0).mask(maximum.eq(rolling.min()), 0.0)
        result[f"rolling_median_{window}"] = rolling.median()
        result[f"rolling_max_{window}"] = maximum
        result[f"rolling_count_{window}"] = anchor.rolling(window, min_periods=0).count().astype("uint16")

    window = max(ROLLING_WINDOWS)
    position = pd.Series(np.arange(len(anchor)), index=anchor.index, dtype=float)
    age = position - position.where(anchor.notna()).ffill()
    result["last_observed_age_hours"] = age.where(age.lt(window))
    zero_count = anchor.eq(0).rolling(window, min_periods=0).sum()
    observed = result[f"rolling_count_{window}"]
    result["recent_zero_fraction"] = zero_count / observed.where(observed.gt(0))
    result["last_known_missing"] = anchor.isna().astype("uint8")
    if min_lag in RECENT_WINDOWS:
        width = RECENT_WINDOWS[min_lag]
        recent = anchor.rolling(width, min_periods=1).mean()
        previous = anchor.shift(168).rolling(width, min_periods=1).mean()
        result["recent_vs_week_log_ratio"] = np.log1p(recent) - np.log1p(previous)
    return pd.DataFrame(result, index=values.index)


def build_features(df: pd.DataFrame, min_lag: int) -> pd.DataFrame:
    """One row per series/hour on a sorted, regular grid. Volume is only read at causal lags."""
    lags = hourly_lags(min_lag)
    grid = _ordered_history(df)
    grouped = grid.groupby(SERIES_KEY, observed=True, sort=False)
    if not grouped.ts.diff().dropna().eq(pd.Timedelta(hours=1)).all():
        raise ValueError("Reindex each series to a regular hourly grid before building features")

    keys = grid[KEY].copy()
    keys["bank_channel"] = _categorical(keys.bank_id.astype("string") + "/" + keys.channel.astype("string"),
                                       "bank_channel")
    names = [f"lag_{lag}" for lag in lags]
    lagged = grouped.tx_count.shift(list(lags))
    lagged.columns = names
    same_hour = lagged[[f"lag_{lag}" for lag in NORMAL_LAGS]]
    normal = same_hour.mean(axis=1).rename("normal")
    level = pd.DataFrame({"normal": normal, "log_normal": np.log1p(normal),
                          "normal_obs": same_hour.count(axis=1).astype("uint8")})
    if grid.empty:
        windows = _window_statistics(grid.tx_count, min_lag)
    else:
        windows = pd.concat([_window_statistics(rows.tx_count, min_lag) for _, rows in grouped]).reindex(grid.index)
    return pd.concat([keys, pd.DataFrame(_time_columns(grid.ts)), lagged, level, windows], axis=1)


def relative_target(tx_count: pd.Series, normal: pd.Series) -> pd.Series:
    """Architecture §3.4 target. The caller applies observation and training masks."""
    return (np.log1p(tx_count) - np.log1p(normal)).rename("target_log_ratio")


def add_trends(features):
    """Add the causal trend features used by the optimized boosters."""
    recent = features["lag_168"] * 0.65 + features["lag_336"] * 0.35
    recent = recent.fillna(features["lag_168"]).fillna(features["lag_336"])
    older = features[["lag_504", "lag_672"]].mean(axis=1)
    return features.assign(
        recent_same_hour=recent,
        seasonal_change=np.log1p(recent) - np.log1p(older),
        weekly_level_change=np.log1p(features.rolling_mean_168) - np.log1p(features.rolling_mean_672),
    )


def to_volume(prediction, normal, *, target="ratio"):
    prediction = np.asarray(prediction, dtype=float)
    if target == "ratio":
        prediction = np.expm1(np.log1p(np.asarray(normal, dtype=float)) + prediction)
    return np.clip(prediction, 0.0, None)


def _bank_table(banks):
    metadata = banks.rename(columns=str.lower).set_index("bank_id")
    if metadata.index.has_duplicates or metadata.index.isna().any():
        raise ValueError("Bank metadata needs a unique row per bank")
    return metadata


def _launches(metadata, series):
    launches = {}
    for bank_id, channel in series:
        field = f"launch_{channel.lower()}"
        if bank_id not in metadata.index or field not in metadata:
            raise ValueError(f"Missing launch metadata for {bank_id}/{channel}")
        launch = algiers_time(metadata.at[bank_id, field])
        if launch != launch.floor("h"):
            raise ValueError(f"Unaligned launch time for {bank_id}/{channel}")
        launches[bank_id, channel] = launch
    return launches


def add_context(features, events, banks, as_of, min_lag, *, audit=None, scenario=False):
    """Add fixed bank metadata and the calendar version known at each origin."""
    expected_lags = [f"lag_{lag}" for lag in hourly_lags(min_lag)]
    if [name for name in features if name.startswith("lag_")] != expected_lags:
        raise ValueError("The feature table belongs to a different min_lag")
    if isinstance(as_of, pd.Series):
        if not as_of.index.equals(features.index):
            raise ValueError("The per-row origins must share the feature row index")
        origins = algiers_times(as_of)
        if not origins.eq(origins.dt.floor("h")).all():
            raise ValueError("Feature origins must align to the hour")
    else:
        origins = algiers_time(as_of)
        if origins != origins.floor("h"):
            raise ValueError("Feature origins must align to the hour")
    leads = features.ts - origins
    if (leads < pd.Timedelta(hours=1)).any() or (leads > pd.Timedelta(hours=min_lag)).any():
        raise ValueError("Origins must give leads between 1 and min_lag")

    metadata = _bank_table(banks)
    unique_series = features[SERIES_KEY].drop_duplicates()
    launches = _launches(metadata, unique_series.itertuples(index=False, name=None))
    launch_times = [launches[key] for key in features[SERIES_KEY].itertuples(index=False, name=None)]
    starts = algiers_times(pd.Series(launch_times, index=features.index))
    if features.ts.lt(starts).any():
        raise ValueError("Feature target is before channel launch")
    bank_rows = metadata.reindex(features.bank_id.astype("string").tolist())
    bank_rows.index = features.index
    bank_context = pd.DataFrame(index=features.index)
    bank_type = bank_rows.get("bank_type", pd.Series(pd.NA, index=features.index))
    bank_context["bank_type"] = _categorical(bank_type, "bank_type")
    for column in BANK_FEATURES:
        bank_context[column] = pd.to_numeric(bank_rows.get(column, pd.Series(np.nan, index=features.index))).astype("float32")
    bank_context["channel_age_days"] = (features.ts - starts).dt.days.astype("int32")
    calendar = build_event_matrix(events, banks, features[KEY], origins, audit=audit, scenario=scenario)
    return pd.concat([features, bank_context, calendar], axis=1)


def build_inference_features(history, events, banks, as_of, target_hours, min_lag, *, audit=None, scenario=False):
    """Reindex authorized history through the target hours using only observed past values."""
    origin = algiers_time(as_of)
    hours = pd.DatetimeIndex(algiers_times(pd.Series(target_hours)))
    if origin != origin.floor("h") or hours.empty or hours.has_duplicates:
        raise ValueError("Inference requires an hourly origin and unique target hours")
    if not (hours == hours.floor("h")).all() or (hours <= origin).any() or (
            hours > origin + pd.Timedelta(hours=min_lag)).any():
        raise ValueError("Targets must be hourly and between lead 1 and min_lag")
    metadata = _bank_table(banks)
    launches = _launches(metadata, ((bank, channel) for bank in metadata.index for channel in CHANNELS))
    known = history.loc[history.bank_id.isin(metadata.index), [*KEY, "tx_count"]].copy()
    known["ts"] = algiers_times(known.ts)
    known = _ordered_history(known.loc[known.ts.le(origin)])
    grouped = {(bank, channel): rows.set_index("ts").tx_count
               for (bank, channel), rows in known.groupby(SERIES_KEY, observed=True, sort=False)}
    first = hours.min() - pd.Timedelta(hours=history_lookback(min_lag))
    grids = []
    for (bank, channel), launch in launches.items():
        if launch > origin:
            continue
        index = pd.date_range(max(first, launch), hours.max(), freq="h", name="ts")
        series = grouped.get((bank, channel), pd.Series(dtype="float64"))
        values = series.reindex(index).rename("tx_count").reset_index()
        grids.append(values.assign(bank_id=bank, channel=channel))
    grid = pd.concat(grids, ignore_index=True) if grids else pd.DataFrame(columns=[*KEY, "tx_count"])
    features = build_features(grid, min_lag)
    targets = features.loc[features.ts.isin(hours)].reset_index(drop=True)
    return add_context(targets, events, banks, origin, min_lag, audit=audit, scenario=scenario)
