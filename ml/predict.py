"""Seasonal naive forecasting stub for the M1 → M2 contract in PLAN.md."""
import numpy as np
import pandas as pd

from ml.config import CHANNELS, HORIZONS, PEAK_MIN_VOLUME, PEAK_PCT, TZ

HOURS_PER_WEEK = 168
NORMAL_WEEKS = (1, 2, 3, 4)
PROFILE_DAYS = 28
STUB_BAND = 0.15
POINT_TYPES = {
    "bank_id": "string",
    "channel": "string",
    "ts": pd.DatetimeTZDtype(unit="ns", tz=TZ),
    "lead": "int64",
    "yhat": "float64",
    "lo": "float64",
    "hi": "float64",
    "baseline": "float64",
    "normal": "float64",
    "is_peak": "bool",
    "scenario_yhat": "Float64",
}


class ForecastHistoryError(ValueError):
    """A series active at the origin has no usable historical observation."""


def _hour(value, field):
    timestamp = pd.Timestamp(value)
    if pd.isna(timestamp) or timestamp.tzinfo is None:
        raise ValueError(f"{field} requires a timestamp with an explicit UTC offset")
    timestamp = timestamp.tz_convert(TZ)
    if timestamp != timestamp.floor("h"):
        raise ValueError(f"{field} must start on the hour in UTC+01:00")
    return timestamp


def _known_history(history, bank_ids, as_of):
    known = history.loc[history.bank_id.isin(bank_ids), ["bank_id", "channel", "ts", "tx_count"]].copy()
    if isinstance(known.ts.dtype, pd.DatetimeTZDtype):
        known["ts"] = known.ts.dt.tz_convert(TZ)
    else:
        stamps = known.ts.astype("string")
        if not stamps.str.contains(r"(?:Z|[+-]\d{2}:\d{2})$", na=False).all():
            raise ValueError("history.ts requires timestamps with explicit UTC offsets")
        known["ts"] = pd.to_datetime(stamps, format="ISO8601", utc=True).dt.tz_convert(TZ)
    if not known.ts.eq(known.ts.dt.floor("h")).all():
        raise ValueError("history.ts must start on the hour in UTC+01:00")
    known = known.loc[known.ts.le(as_of)]
    if not known.channel.isin(CHANNELS).all():
        raise ValueError("history contains an unknown channel")
    return known.groupby(["bank_id", "channel"], observed=True, sort=False)


def _series_observations(history, bank_id, channel, launch):
    key = (bank_id, channel)
    if key not in history.groups:
        raise ForecastHistoryError(f"No observations available for {bank_id}/{channel} at the forecast origin")
    rows = history.get_group(key)
    rows = rows.loc[rows.ts.ge(launch)]
    if rows.ts.duplicated().any():
        raise ValueError(f"Duplicate hourly history for {bank_id}/{channel}")
    values = pd.to_numeric(rows.set_index("ts").tx_count, errors="raise").dropna().astype(float)
    if values.empty:
        raise ForecastHistoryError(f"No observations available for {bank_id}/{channel} at the forecast origin")
    if not np.isfinite(values).all() or values.lt(0).any():
        raise ValueError(f"Invalid observed volumes for {bank_id}/{channel}")
    return values


def _hour_of_week(hours):
    return hours.day_of_week * 24 + hours.hour


def _fallback(observed, targets, as_of):
    # Use both real zeros and positive observations when estimating the profile.
    weekly = observed.groupby(_hour_of_week(observed.index)).median()
    same_hour_of_week = pd.Series(weekly.reindex(_hour_of_week(targets)).to_numpy(), index=targets)
    recent = observed.loc[observed.index > as_of - pd.Timedelta(days=PROFILE_DAYS)]
    if recent.empty:
        recent = observed
    mean = observed.mean()
    scale = recent.mean() / mean if mean > 0 else 1.0
    hourly = observed.groupby(observed.index.hour).mean()
    adjusted = pd.Series(hourly.reindex(targets.hour).to_numpy() * scale, index=targets)
    return same_hour_of_week.fillna(adjusted).fillna(recent.median())


def _levels(observed, targets, as_of):
    lags = pd.DataFrame({
        week: observed.reindex(targets - pd.Timedelta(hours=week * HOURS_PER_WEEK)).to_numpy()
        for week in NORMAL_WEEKS
    }, index=targets)
    baseline = lags[1].fillna(lags[2]).fillna(lags[3])
    normal = lags.mean(axis=1)
    if baseline.isna().any():
        fallback = _fallback(observed, targets[baseline.isna()], as_of)
        baseline = baseline.fillna(fallback)
        normal = normal.fillna(fallback)
    return baseline, normal


def forecast(
    history: pd.DataFrame,
    events: pd.DataFrame,
    banks: pd.DataFrame,
    as_of: pd.Timestamp,
    bank_ids: list[str],
    scenario_events: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Return the 168 hours after as_of for each requested series active at as_of.

    History is limited to the same bank/channel between launch and as_of inclusive.
    SQL launch fields are lower-case; the student CSV names are also accepted.
    Both event arguments are reserved for later stages. The ±15% band is provisional.
    """
    origin = _hour(as_of, "as_of")
    scope = set(bank_ids)
    if not scope:
        return pd.DataFrame({name: pd.Series(dtype=dtype) for name, dtype in POINT_TYPES.items()})
    requested = banks.loc[banks.bank_id.isin(scope)].set_index("bank_id")
    if set(requested.index) != scope or requested.index.has_duplicates:
        raise ValueError("Provide exactly one bank metadata row for each requested bank_id")

    leads = np.arange(1, HORIZONS[-1] + 1)
    targets = origin + pd.to_timedelta(leads, unit="h")
    known = _known_history(history, scope, origin)
    parts = []
    for bank_id, bank in requested.sort_index().iterrows():
        for channel in CHANNELS:
            sql_field = f"launch_{channel.lower()}"
            raw_field = f"launch_{channel}"
            launch = _hour(bank.get(sql_field, bank.get(raw_field)), sql_field)
            if launch > origin:
                continue
            volume = _series_observations(known, bank_id, channel, launch)
            baseline, normal = _levels(volume, targets, origin)
            high = baseline * (1 + STUB_BAND)
            if not (np.isfinite(high).all() and np.isfinite(normal).all()):
                raise ValueError(f"Non-finite forecast for {bank_id}/{channel}")
            parts.append(pd.DataFrame({
                "bank_id": bank_id,
                "channel": channel,
                "ts": targets,
                "lead": leads,
                "yhat": baseline,
                "lo": (baseline * (1 - STUB_BAND)).clip(lower=0),
                "hi": high,
                "baseline": baseline,
                "normal": normal,
                "is_peak": normal.gt(0) & baseline.ge(normal * (1 + PEAK_PCT)) & baseline.ge(PEAK_MIN_VOLUME),
                "scenario_yhat": pd.NA,
            }, index=targets))
    if not parts:
        return pd.DataFrame({name: pd.Series(dtype=dtype) for name, dtype in POINT_TYPES.items()})
    return pd.concat(parts, ignore_index=True).astype(POINT_TYPES)


def explain(
    history: pd.DataFrame,
    events: pd.DataFrame,
    banks: pd.DataFrame,
    as_of: pd.Timestamp,
    bank_ids: list[str],
    scenario_events: pd.DataFrame | None = None,
) -> list[dict]:
    """Return no event effects while the baseline is the only forecast engine."""
    return []
