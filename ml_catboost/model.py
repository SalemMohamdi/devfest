"""CatBoost ensemble forecast (team model): the entry point the backend calls when FORECAST_MODEL=catboost.

Adapted from the team's `ml/stage6.py` (preparing-integration branch, 0d8c1ec). Same forecast logic, with four
changes so it fits our platform:
1. it serves the RELEASED ENSEMBLE (CatBoost + LightGBM quantiles + calibration, `runtime.ForecastModel`), the
   model whose October results are in `artifacts/metrics.json`, instead of the CatBoost member alone;
2. it answers for the live demo origin (AS_OF = 2026-10-31 23:00, release models + saved November features)
   and for replays from 2026-09-30 23:00 to the demo clock (the team's October checkpoint "f4", trained up to
   30/09/2026: the exact models measured in artifacts/metrics.json; features rebuilt from history up to the
   origin only). Earlier origins raise `CatBoostUnavailable` and the backend uses LightGBM for them;
3. no database and no PostgreSQL: the backend passes the events as DataFrames, bank data comes from data/raw;
4. an event's effect is measured over ITS OWN hours and channels (the original summed every hour that moved,
   and a high-impact event nudges the "hours to next big event" input a week around it, which diluted a
   +38 % effect into "+3.5 %").

`forecast()` returns (points, explanations):
- points: one row per bank x channel x lead: ts, lead, yhat (P50), lo (P10), hi (P90) = 80 % range, baseline,
  normal (= the usual level, median of the same slot over 4 weeks), scenario_yhat ("si approuvé" curve);
- explanations: forecast with vs without each event (estimate + range), never a causal claim.
"""
import json
from copy import copy
from dataclasses import replace
from functools import cache
from pathlib import Path

import numpy as np
import pandas as pd

from ml_catboost.events import CHANNELS, EventTimeline
from ml_catboost.events import local_times
from ml_catboost.features import HORIZONS, NOVEMBER, attach_events, static_features
from ml_catboost.runtime import KEY, ForecastModel

MODEL_VERSION = "catboost_ensemble"
REPLAY_VERSION = "catboost_ensemble_replay_to_2026_09_30"
ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = Path(__file__).resolve().parent / "artifacts"
RAW = ROOT / "data" / "raw"
HISTORY_START = pd.Timestamp("2025-01-01T00:00:00+01:00")
HISTORY_END = pd.Timestamp("2026-10-31T23:00:00+01:00")  # last observed hour = demo clock (AS_OF)
REPLAY_START = pd.Timestamp("2026-09-30T23:00:00+01:00")  # first origin of the October checkpoint
MODELS = {"H1": (1, 1, 1), "H24": (2, 24, 24), "H168": (25, 168, 168)}  # first lead, last lead, model horizon
QUANTILES = ["p10", "p50", "p90", "p99"]
FORECAST_HOURS = max(HORIZONS)


class CatBoostUnavailable(RuntimeError):
    """The CatBoost ensemble cannot answer this request (replay origin, missing file...): use LightGBM."""


def is_live(as_of) -> bool:
    """The live demo clock: release models + saved November features."""
    origin = pd.Timestamp(as_of)
    return HISTORY_END <= origin and origin + pd.Timedelta(hours=FORECAST_HOURS) <= NOVEMBER[-1]


def available_for(as_of) -> bool:
    """True when the ensemble can forecast from this origin: the live clock, or a replay origin covered by the
    October checkpoint (models trained up to 30/09, so they never saw the replayed weeks)."""
    origin = pd.Timestamp(as_of)
    return is_live(origin) or REPLAY_START <= origin < HISTORY_END


def model_label(as_of) -> str:
    """Name of the model that really serves this origin (stored on each run, shown in the UI)."""
    return MODEL_VERSION if is_live(as_of) else REPLAY_VERSION


def _offsets(rows, horizon):
    return {(r["bank_id"], r["channel"]): (r["interval_offset"], r["upper_tail_offset"])
            for r in rows if r["horizon_hours"] == horizon}


@cache
def _models(replay: bool = False) -> dict[int, ForecastModel]:
    try:
        if replay:  # checkpoint f4: its own calibration offsets per horizon
            folder = ARTIFACTS / "replay_f4"
            return {h: ForecastModel(folder / f"h{h}", _offsets(json.loads(
                (folder / f"h{h}" / "offsets.json").read_text(encoding="utf-8")), h)) for h in HORIZONS}
        rows = json.loads((ARTIFACTS / "calibration.json").read_text(encoding="utf-8"))
        return {h: ForecastModel(ARTIFACTS / f"h{h}", _offsets(rows, h)) for h in HORIZONS}
    except Exception as exc:  # noqa: BLE001
        raise CatBoostUnavailable(f"CatBoost ensemble files unavailable: {exc}") from exc


@cache
def _saved_features(horizon: int) -> pd.DataFrame:
    try:
        return pd.read_parquet(ARTIFACTS / f"static_h{horizon}.parquet")
    except (OSError, ValueError) as exc:
        raise CatBoostUnavailable(f"Saved features for +{horizon}h are unavailable.") from exc


@cache
def bank_metadata() -> pd.DataFrame:
    return pd.read_csv(RAW / "banks.csv", encoding="utf-8").set_index("bank_id", drop=False)


@cache
def _seed_audit_ids() -> frozenset[str]:
    audit = pd.read_csv(RAW / "event_audit_log.csv", usecols=["audit_id"], encoding="utf-8")
    return frozenset(audit.audit_id)


def _continuous(history, bank_id, cutoff):
    """One row per hour and channel from HISTORY_START to the origin; feed gaps stay null (never 0)."""
    if history is None or history.empty:
        raise CatBoostUnavailable(f"No transaction history for {bank_id}: replay impossible.")
    start, end = local_times([HISTORY_START, cutoff])
    hours = pd.date_range(start, end, freq="h").as_unit("ns")
    keys = pd.MultiIndex.from_product([[bank_id], CHANNELS, hours], names=KEY)
    history = history.loc[history.bank_id.eq(bank_id)].assign(timestamp_hour=local_times(history.timestamp_hour))
    return history.loc[history.timestamp_hour <= end].set_index(KEY)[["tx_count", "declined_count"]] \
        .reindex(keys).reset_index()


def _buckets(origin, bank_id, history=None):
    if not available_for(origin):
        raise CatBoostUnavailable("No CatBoost checkpoint covers this origin.")
    live = is_live(origin)
    models = _models(replay=not live)
    series = None if live else _continuous(history, bank_id, origin)  # data up to the origin only
    buckets = []
    for first, last, horizon in MODELS.values():
        low, high = origin + pd.to_timedelta([first, last], unit="h")
        if live:
            static = _saved_features(horizon)
            rows = static.loc[static.bank_id.eq(bank_id) & static.timestamp_hour.between(low, high)]
        else:
            rows = static_features(series, pd.date_range(low, high, freq="h"), bank_metadata().loc[[bank_id]],
                                   horizon, observed_until=origin)
        if len(rows) != len(CHANNELS) * (last - first + 1) or rows.duplicated(KEY).any():
            raise CatBoostUnavailable(f"Incomplete saved features for {bank_id} at +{horizon}h.")
        buckets.append((horizon, rows, models[horizon]))
    return buckets


def _predict(buckets, timeline, overrides, pending=()):
    pieces = []
    for horizon, rows, model in buckets:
        features = attach_events(rows, timeline, pending=pending, overrides=overrides)
        result = features[KEY + ["reference_tx", "baseline_naive_tx"]].copy()
        estimates = model.predictions(features)
        if estimates.shape != (len(features), len(QUANTILES)) or not np.isfinite(estimates).all():
            raise CatBoostUnavailable(f"Invalid estimates for +{horizon}h.")
        result[QUANTILES] = estimates
        pieces.append(result)
    return pd.concat(pieces, ignore_index=True)


def _explain(buckets, timeline, forecast, events, origin, overrides, pending=()):
    """Forecast with vs without each event, over the hours it changes (estimate, not a certainty)."""
    explanations = []
    start, end = forecast.timestamp_hour.min().value, forecast.timestamp_hour.max().value
    for event_id, event in events.items():
        if event.end < start or event.start > end:
            continue
        without_event = copy(timeline)
        without_event.versions = {eid: value for eid, value in timeline.versions.items() if eid != event_id}
        reference = _predict(buckets, without_event, overrides, pending)
        changed = ~np.isclose(forecast.p50, reference.p50)
        ts = forecast.timestamp_hour.to_numpy(dtype="datetime64[ns]").astype("int64")
        own = changed & (ts >= event.start) & (ts <= event.end) & forecast.channel.isin(event.channels).to_numpy()
        if own.any():  # the event's own window; else (rare) every hour it moved
            changed = own
        old = reference.loc[changed, QUANTILES].sum()
        if old.p50 <= 0:
            continue
        new = forecast.loc[changed, QUANTILES].sum()
        explanations.append({
            "event_id": event_id, "title": event.title, "status": event.status,
            "effect_pct": 100 * (new.p50 - old.p50) / old.p50,
            "effect_lo_pct": 100 * (new.p10 - old.p90) / old.p50,
            "effect_hi_pct": 100 * (new.p90 - old.p10) / old.p50,
            "start": pd.Timestamp(event.start, tz="UTC").tz_convert(origin.tz),
            "end": pd.Timestamp(event.end, tz="UTC").tz_convert(origin.tz),
        })
    return explanations


def _event_context(origin, bank_id, calendar, declarations, audit):
    timeline = EventTimeline(calendar, declarations, audit, bank_metadata().loc[[bank_id]])
    # Live calls use recent app changes. Replays use the version known at the forecast origin.
    seeded = _seed_audit_ids()
    overrides = {eid for eid, actions in timeline.actions.items()
                 if any(action["audit_id"] not in seeded for action in actions)} if is_live(origin) else set()
    return timeline, overrides


def hourly_contributions(*, as_of, bank_id, calendar, declarations, audit, hours, channel, history=None):
    """Feature contributions for selected hours and per-event estimates from removing one event."""
    origin = pd.Timestamp(as_of)
    timeline, overrides = _event_context(origin, bank_id, calendar, declarations, audit)
    for horizon, rows, model in _buckets(origin, bank_id, history):
        rows = rows.loc[rows.timestamp_hour.isin(hours)]
        if channel != "ALL":
            rows = rows.loc[rows.channel.eq(channel)]
        if rows.empty:
            continue

        features = attach_events(rows, timeline, overrides=overrides)
        names, shap = model.median_contributions(features)
        official = model.predictions(features)[:, 1]
        effect_by_hour = {}
        for event_id, versions in timeline.versions.items():
            event = versions[-1] if event_id in overrides and versions else timeline.at(event_id, origin)
            if event is None or event.status not in ("confirmé", "estimé", "approuvé"):
                continue
            selected = features.timestamp_hour.between(
                pd.Timestamp(event.start, tz="UTC"), pd.Timestamp(event.end, tz="UTC"),
            ) & features.channel.isin(event.channels)
            if not selected.any():
                continue
            without = copy(timeline)
            without.versions = {eid: value for eid, value in timeline.versions.items() if eid != event_id}
            selected_rows = features.loc[selected, rows.columns]
            reference = model.predictions(attach_events(selected_rows, without, overrides=overrides))[:, 1]
            for ts, effect in zip(features.loc[selected, "timestamp_hour"], official[selected] - reference):
                effects = effect_by_hour.setdefault(ts, {})
                effects[event_id] = effects.get(event_id, 0.0) + float(effect)

        for ts, group in features.groupby("timestamp_hour", sort=False).indices.items():
            values = shap[group].sum(axis=0)
            yield ts, float(values[-1]), dict(zip(names, map(float, values[:-1]))), effect_by_hour.get(ts, {})


def forecast(*, as_of, bank_id, calendar, declarations, audit, history=None, event_preview=None):
    """Forecast + event effects of ONE bank for the 168 h after `as_of`.

    history (replay only): the bank's hourly rows (bank_id, channel, timestamp_hour, tx_count, declined_count) up
    to `as_of`; the live origin uses the saved November features instead.

    calendar / declarations / audit: the events this bank may use, in the raw CSV vocabulary (columns of
    calendar_events.csv, declared_events.csv, event_audit_log.csv). The caller decides which events these are
    (CLAUDE.md §7.5/§7.8: shared calendar + the bank's own declarations only).
    event_preview (live comparison): one event id and its hypothetical EventVersion changes,
    with None changes for removal."""
    origin = pd.Timestamp(as_of)
    buckets = _buckets(origin, bank_id, history)
    timeline, overrides = _event_context(origin, bank_id, calendar, declarations, audit)
    official = _predict(buckets, timeline, overrides)
    if event_preview is not None:
        event_id, changes = event_preview
        versions = timeline.versions.get(event_id)
        preview = official
        explanations = []
        if versions:
            scenario = copy(timeline)
            scenario.versions = timeline.versions.copy()
            if changes is None:
                del scenario.versions[event_id]
            else:
                scenario.versions[event_id] = (replace(versions[-1], **changes),)
            # A hypothetical approval or edit is known at the live origin, just like a saved app change.
            preview = _predict(buckets, scenario, overrides | {event_id})
    else:
        known = {}
        for event_id, versions in timeline.versions.items():
            event = versions[-1] if event_id in overrides and versions else timeline.at(event_id, origin)
            if event is not None:
                known[event_id] = event
        pending = tuple(eid for eid, event in known.items() if event.status == "en_attente")
        proposals = {eid for eid, event in known.items() if event.status == "proposé"}
        scenario = timeline
        if proposals:
            confidence = calendar.set_index("event_id").confidence_level
            scenario = copy(timeline)
            scenario.versions = {
                eid: tuple(replace(version, status="estimé", confidence=float(confidence.get(eid, version.confidence)))
                           if version.status == "proposé" else version for version in versions)
                if eid in proposals else versions for eid, versions in timeline.versions.items()
            }
        preview = _predict(buckets, scenario, overrides, pending) if pending or proposals else None
        published = {eid: event for eid, event in known.items() if event.status in ("confirmé", "estimé", "approuvé")}
        explanations = _explain(buckets, timeline, official, published, origin, overrides)
        if preview is not None:
            scenario_events = {eid: known[eid] for eid in (*pending, *sorted(proposals))}
            explanations += _explain(buckets, scenario, preview, scenario_events, origin, overrides, pending)
    points = official.rename(columns={
        "timestamp_hour": "ts", "baseline_naive_tx": "baseline", "reference_tx": "normal",
        "p10": "lo", "p50": "yhat", "p90": "hi",
    }).drop(columns="p99")
    points["lead"] = ((points.ts - origin).dt.total_seconds() // 3600).astype(int)
    points["scenario_yhat"] = preview.p50.to_numpy() if preview is not None else np.nan
    return points, explanations
