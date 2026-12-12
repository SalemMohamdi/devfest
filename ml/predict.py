"""Point-in-time forecasts and event explanations for the M1 → M2 contract."""
import json
from functools import lru_cache

import numpy as np
import pandas as pd

from ml.config import (ARTIFACTS, CHANNELS, DECLARED_PHASE_HOURS, EVENT_AFTER_HOURS, EVENT_BEFORE_HOURS,
                       FORECAST_DECIMALS, HORIZONS, KEY, ML4_REPORTS, MODELS, PEAK_MIN_VOLUME,
                       PEAK_PCT, PEAK_THRESHOLD_FILE, TZ)
from ml.bands import band_metadata, bounds, load_bands
from ml.clean import sha256
from ml.events import EVENT_COLUMNS, EventHistory, build_event_matrix
from ml.features import add_trends, build_inference_features, to_volume
from ml.selection import json_fingerprint, selected_horizons, serving_metrics
from ml.uplift import PHASE_EFFECTS_FILE, UPLIFT_FILE, declared_factors, historical_uplift

MODEL_VERSION = "ml9_per_horizon_selection"  # final boosters, trained through 2026-10-31
REPLAY_LABEL = "ml8_replay_to_2026_04_30"  # boosters used for replays before the release cutoff
BASELINE_LABEL = "seasonal_baseline_with_uplift"  # no booster loaded: weekly baseline + ML-6 event factors
MODEL_DIRECTORY = ML4_REPORTS / "final_optimization"  # experiment output (git-ignored), fallback for replays
REPLAY_SUBDIR = "replay"  # committed copy of the replay boosters, under ml/artifacts/
HOURS_PER_WEEK = 168
NORMAL_WEEKS = (1, 2, 3, 4)
PROFILE_DAYS = 28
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


def seasonal_forecast(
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
    Estimated calendar events can widen the calibrated baseline band.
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
            if not (np.isfinite(baseline).all() and np.isfinite(normal).all()):
                raise ValueError(f"Non-finite forecast for {bank_id}/{channel}")
            parts.append(pd.DataFrame({
                "bank_id": bank_id,
                "channel": channel,
                "ts": targets,
                "lead": leads,
                "yhat": baseline,
                "lo": baseline,
                "hi": baseline,
                "baseline": baseline,
                "normal": normal,
                "is_peak": normal.gt(0) & baseline.ge(normal * (1 + PEAK_PCT)) & baseline.ge(PEAK_MIN_VOLUME),
                "scenario_yhat": pd.NA,
            }, index=targets))
    if not parts:
        return pd.DataFrame({name: pd.Series(dtype=dtype) for name, dtype in POINT_TYPES.items()})
    points = pd.concat(parts, ignore_index=True)
    bands = load_bands(origin)
    uncertainty = 0
    if bands is not None and {"status", "source", "event_id"} <= set(events):
        estimated = events.loc[events.source.eq("calendar") & events.status.eq("estime")]
        if not estimated.empty:
            uncertainty = build_event_matrix(estimated, requested.reset_index(), points, origin).event_uncertainty
    points["lo"], points["hi"] = bounds(points.yhat, points.lead, points.channel, bands, uncertainty)
    return points.astype(POINT_TYPES)


@lru_cache(maxsize=4)
def _read_uplift(path, signature):
    table = json.loads(path.read_text(encoding="utf-8"))
    return table, json_fingerprint(historical_uplift(table))


@lru_cache(maxsize=4)
def _read_phase_effects(path, signature):
    return json.loads(path.read_text(encoding="utf-8"))


def _release_uplift(table, signature):
    """Load the additional phase estimates only for the release they were fitted with."""
    try:
        data = _read_phase_effects(PHASE_EFFECTS_FILE, PHASE_EFFECTS_FILE.stat().st_mtime_ns)
    except (FileNotFoundError, json.JSONDecodeError):
        return table
    if (isinstance(data, dict) and data.get("hours") == DECLARED_PHASE_HOURS
            and data.get("uplift_sha256") == signature and data.get("trained_through") == table["trained_through"]
            and isinstance(data.get("by_type"), dict)):
        return {**table, "by_phase": data["by_type"]}
    return table


@lru_cache(maxsize=12)
def _load_booster(path, signature, expected_hash):
    try:
        import lightgbm as lgb
    except ImportError:
        return None

    if sha256(path) != expected_hash:
        return None
    return lgb.Booster(model_file=str(path))


def _load_selected(directories, policy, checksums):
    """Load each selected horizon from the first directory holding a file with the expected checksum."""
    if not isinstance(directories, (list, tuple)):
        directories = (directories,)
    models = {}
    for horizon in sorted(policy.intersection(HORIZONS)):
        expected = checksums.get(str(horizon))
        if not expected:
            continue
        for directory in directories:
            path = directory / f"model_h{horizon}.txt"
            if path.is_file():
                model = _load_booster(path, path.stat().st_mtime_ns, expected)
                if model is not None:
                    models[horizon] = model
                    break
    return models


def _artifacts(origin):
    """(event table, loaded boosters by horizon, calibrated bands?) for this origin."""
    return _artifacts_with_source(origin)[:3]


def _artifacts_with_source(origin):
    """Same as `_artifacts`, plus where the boosters come from: "release", "replay" or None."""
    try:
        table, uplift_hash = _read_uplift(UPLIFT_FILE, UPLIFT_FILE.stat().st_mtime_ns)
    except FileNotFoundError:
        return None, {}, False, None
    current = band_metadata()
    quantiles_hash = json_fingerprint(current)
    policy = selected_horizons(quantiles_hash)
    release = serving_metrics(quantiles_hash).get("release")
    if release and origin >= pd.Timestamp(release["trained_through"]):
        final_table = table.get("release")
        if (final_table and release.get("quantiles_sha256") == quantiles_hash
                and json_fingerprint(final_table) == release.get("uplift_sha256")):
            checksums = {h: model["sha256"] for h, model in release["models"].items()}
            models = _load_selected(ARTIFACTS, policy, checksums)
            return _release_uplift(final_table, release["uplift_sha256"]), models, True, "release" if models else None
    compatible = (current.get("uplift_sha256") == uplift_hash
                  and origin >= pd.Timestamp(current["calibrated_through"]))
    # Replays before the release cutoff use the boosters trained up to 30 April (no future data).
    # They are committed in ml/artifacts/replay/ so every clone has them; the experiment folder is a fallback.
    replay_dirs = (ARTIFACTS / REPLAY_SUBDIR, MODEL_DIRECTORY)
    models = _load_selected(replay_dirs, policy, current.get("optimized_model_sha256", {})) if compatible else {}
    return table, models, compatible, "replay" if models else None


def model_label(as_of):
    """Name of the engine `forecast()` really serves at this origin, for the run record and the API.

    Never claims LightGBM when no booster is loaded (missing file, checksum mismatch, origin before calibration)."""
    table, models, _, source = _artifacts_with_source(_hour(as_of, "as_of"))
    if not models:
        name = BASELINE_LABEL
    else:
        name = MODEL_VERSION if source == "release" else REPLAY_LABEL
    if models and sorted(models) != list(HORIZONS):
        name += "".join(f"_h{h}" for h in sorted(models))
    if table and table.get("by_phase"):
        name += "_phase_effects"
    return name


@lru_cache(maxsize=4)
def _read_triggers(path, signature):
    return json.loads(path.read_text(encoding="utf-8"))


def peak_triggers():
    """{horizon: forecast increase that announces a peak}, calibrated on June by `python -m ml.peak_threshold`.

    Empty when the file is missing, invalid, or calibrated against other bands: then the plain +30 % rule applies.
    The definition of a REAL peak never changes (observed >= normal x 1.30 and >= 100 tx/h)."""
    try:
        data = _read_triggers(PEAK_THRESHOLD_FILE, PEAK_THRESHOLD_FILE.stat().st_mtime_ns)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    if data.get("quantiles_sha256") != json_fingerprint(band_metadata()):
        return {}
    triggers = {}
    for horizon in HORIZONS:
        value = data.get("triggers", {}).get(str(horizon))
        if isinstance(value, (int, float)) and 0 < value <= PEAK_PCT:
            triggers[horizon] = float(value)
    return triggers


def peak_margins(as_of):
    """List of 168 factors (lead 1..168) for the backend peak rules: yhat >= N x (1 + pct) x margin.

    margin = (1 + calibrated trigger) / (1 + 30 %) where a LightGBM booster serves that lead, 1.0 elsewhere
    (baseline, missing booster or no calibration). With the default +30 % rule this gives exactly the calibrated
    trigger; a stricter admin rule (e.g. +50 %) is lowered in the same proportion."""
    _, models, _, _ = _artifacts_with_source(_hour(as_of, "as_of"))
    triggers = peak_triggers()
    margins = [1.0] * max(HORIZONS)
    for first, last, horizon in MODELS.values():
        if horizon in models and horizon in triggers:
            for lead in range(first, last + 1):
                margins[lead - 1] = (1 + triggers[horizon]) / (1 + PEAK_PCT)
    return margins


def _scoped_events(events, origin, scope):
    if isinstance(events, EventHistory):
        snapshot = events.snapshot(origin)
    elif events is None or events.empty or not {"source", "event_id", "bank_id"} <= set(events):
        return pd.DataFrame(columns=EVENT_COLUMNS)
    else:
        allowed = events.source.eq("calendar") | events.bank_id.isin(scope)
        snapshot = EventHistory(events.loc[allowed]).snapshot(origin)
    return snapshot.loc[snapshot.source.eq("calendar") | snapshot.bank_id.isin(scope)]


def _predict_points(points, history, events, banks, origin, models, table, *, scenario=False):
    predicted = points.baseline.to_numpy(copy=True)
    optimized = np.zeros(len(points), dtype=bool)
    for first, last, horizon in MODELS.values():
        model = models.get(horizon)
        if model is None:
            continue
        selected = points.lead.between(first, last)
        hours = pd.DatetimeIndex(points.loc[selected, "ts"].unique()).sort_values()
        features = add_trends(build_inference_features(history, events, banks, origin, hours, horizon, scenario=scenario))
        aligned = features.set_index(KEY, drop=False).reindex(pd.MultiIndex.from_frame(points.loc[selected, KEY]))
        valid = aligned.normal.notna().to_numpy()
        if valid.any():
            raw = model.predict(aligned.loc[valid, model.feature_name()], num_threads=2)
            volumes = to_volume(raw, aligned.normal.loc[valid])
            indices = np.flatnonzero(selected)[valid]
            finite = np.isfinite(volumes)
            predicted[indices[finite]] = volumes[finite]
            optimized[indices[finite]] = True
    effects = declared_factors(points, events, origin, table, scenario=scenario)
    return predicted * effects.factor.to_numpy(), optimized, effects


def _prediction_context(history, events, banks, as_of, bank_ids, scenario_events):
    origin = _hour(as_of, "as_of")
    points = seasonal_forecast(history, pd.DataFrame(), banks, origin, bank_ids)
    banks = banks.loc[banks.bank_id.isin(bank_ids)]
    events = _scoped_events(events, origin, bank_ids)
    official = events.loc[events.status.isin(("confirme", "estime", "approuve"))]
    proposals = _scoped_events(scenario_events, origin, bank_ids)
    proposals = proposals.loc[proposals.status.isin(("propose", "en_attente"))
                              & ~proposals.event_id.isin(official.event_id)]
    return origin, points, banks, official, proposals


def forecast(history, events, banks, as_of, bank_ids, scenario_events=None):
    """Serve the official 168-hour prediction and an optional isolated scenario."""
    origin, points, banks, official, proposals = _prediction_context(
        history, events, banks, as_of, bank_ids, scenario_events
    )
    if points.empty:
        return points
    table, models, calibrated = _artifacts(origin)
    yhat, optimized, _ = _predict_points(points, history, official, banks, origin, models, table)
    yhat = np.round(yhat, FORECAST_DECIMALS)
    points["yhat"] = yhat
    estimated = official.loc[official.status.eq("estime") & official.source.eq("calendar")]
    uncertainty = (build_event_matrix(estimated, banks, points, origin).event_uncertainty.to_numpy()
                   if not estimated.empty else np.zeros(len(points)))
    offline_baseline = load_bands(origin, "seasonal_with_uplift") if calibrated else (
        load_bands(origin) if table is None or not official.source.eq("declared").any() else None
    )
    lo, hi = bounds(yhat, points.lead, points.channel, offline_baseline, uncertainty)
    if optimized.any():
        lo[optimized], hi[optimized] = bounds(
            yhat[optimized], points.lead[optimized], points.channel[optimized],
            load_bands(origin, "optimized_lightgbm"), uncertainty[optimized]
        )
    points["lo"], points["hi"] = np.round(lo, FORECAST_DECIMALS), np.round(hi, FORECAST_DECIMALS)
    # Peak announced: forecast >= normal x (1 + trigger). The trigger is the calibrated one (ML-11) on the hours a
    # LightGBM booster actually forecast, +30 % elsewhere.
    trigger = np.full(len(points), PEAK_PCT)
    for first, last, horizon in MODELS.values():
        calibrated = peak_triggers().get(horizon)
        if calibrated is not None:
            trigger[optimized & points.lead.between(first, last).to_numpy()] = calibrated
    points["is_peak"] = (points.normal.gt(0) & points.yhat.ge(points.normal * (1 + trigger))
                         & points.yhat.ge(PEAK_MIN_VOLUME))
    if not proposals.empty:
        scenario = pd.concat([official, proposals], ignore_index=True)
        alternative, _, _ = _predict_points(points, history, scenario, banks, origin, models, table, scenario=True)
        points["scenario_yhat"] = np.round(alternative, FORECAST_DECIMALS)
    points = points.astype(POINT_TYPES)
    points.attrs["optimized_points"] = int(optimized.sum())
    return points


def explain(
    history: pd.DataFrame,
    events: pd.DataFrame,
    banks: pd.DataFrame,
    as_of: pd.Timestamp,
    bank_ids: list[str],
    scenario_events: pd.DataFrame | None = None,
) -> list[dict]:
    """Compare forecasts with and without each visible event touching the horizon."""
    origin, points, banks, official, proposals = _prediction_context(
        history, events, banks, as_of, bank_ids, scenario_events
    )
    if points.empty:
        return []
    table, models, _ = _artifacts(origin)
    active = pd.concat([official, proposals], ignore_index=True)
    active = active.loc[active.start.notna() & active.end.notna()]
    if active.empty:
        return []
    calendar = active.source.eq("calendar")
    declaration_margin = DECLARED_PHASE_HOURS if table and table.get("by_phase") else 0
    lead_up = pd.to_timedelta(np.where(calendar, max(EVENT_BEFORE_HOURS), declaration_margin), unit="h")
    follow_on = pd.to_timedelta(np.where(calendar, max(EVENT_AFTER_HOURS), declaration_margin), unit="h")
    first = active.start.dt.floor("h") - lead_up
    last = active.end.dt.floor("h") + follow_on
    overlapping = active.loc[(first <= points.ts.max()) & (last >= points.ts.min())]
    if overlapping.empty:
        return []
    scenario = not proposals.empty
    with_event, _, effects = _predict_points(points, history, active, banks, origin, models, table, scenario=scenario)
    explanations = []
    for row in overlapping.itertuples(index=False):
        without_event, _, alternatives = _predict_points(
            points, history, active.loc[active.event_id.ne(row.event_id)], banks, origin, models, table, scenario=scenario
        )
        changed = ~np.isclose(with_event, without_event)
        denominator = without_event[changed].sum()
        if not changed.any() or denominator <= 0:
            continue
        effect = 100 * (with_event[changed].sum() / denominator - 1)
        low = high = None
        if row.source == "declared":
            winner = effects.event_id.eq(row.event_id).to_numpy() & changed
            if winner.any():
                uncapped = with_event[winner] / effects.factor.to_numpy()[winner]
                other = alternatives.factor.to_numpy()[winner]
                rest = with_event[changed & ~winner].sum()
                endpoints = [effect]
                for quantile in ("q25", "q75"):
                    values = effects[quantile].to_numpy()[winner]
                    factors = np.where(np.abs(np.log(values)) > np.abs(np.log(other)), values, other)
                    endpoints.append(100 * ((np.sum(uncapped * factors) + rest) / denominator - 1))
                low, high = min(endpoints), max(endpoints)
        explanations.append({"event_id": row.event_id, "title": row.title, "status": row.status,
                             "effect_pct": effect, "effect_lo_pct": low, "effect_hi_pct": high,
                             "start": row.start.isoformat(), "end": row.end.isoformat(),
                             "note": "Effet estimé, pas une certitude"})
    return explanations
