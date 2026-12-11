"""Serve the saved Stage 6 CatBoost transaction quantiles."""

from copy import copy
from dataclasses import replace
from functools import cache
from pathlib import Path

import numpy as np
import pandas as pd
from catboost import CatBoostError, CatBoostRegressor

from app.events import EventTimeline, local_times
from app.features import HORIZONS, NOVEMBER, attach_events, static_features
from app.model_runtime import KEY, model_inputs, postprocess, scale
from ml.config import CHANNELS, HISTORY_END, HISTORY_START, MODELS, ROOT

MODEL_VERSION = "stage6_catboost"
RELEASE_ORIGIN = HISTORY_END.to_pydatetime()
REPLAY_FOLDS = (
    (pd.Timestamp("2026-02-28T23:00:00+01:00"), "f1"),
    (pd.Timestamp("2026-05-31T23:00:00+01:00"), "f2"),
    (pd.Timestamp("2026-08-31T23:00:00+01:00"), "f3"),
    (pd.Timestamp("2026-09-30T23:00:00+01:00"), "f4"),
)
FIRST_REPLAY_ORIGIN = REPLAY_FOLDS[0][0].to_pydatetime()
FINAL_MODELS = ROOT / "models" / "final"
CV_MODELS = ROOT / "models" / "cv"
QUANTILES = ["p10", "p50", "p90", "p99"]
FORECAST_HOURS = max(HORIZONS)
# Leave room for both the forecast window and the event proximity lookahead.
LATEST_FORECAST_ORIGIN = (pd.Timestamp.max - pd.Timedelta(hours=2 * FORECAST_HOURS)).tz_localize("UTC")


class Stage6Unavailable(RuntimeError):
    """A required CatBoost artifact or input is unavailable."""


def _model_folder(origin: pd.Timestamp) -> Path:
    if origin > LATEST_FORECAST_ORIGIN:
        raise ValueError("The requested origin is outside the supported timestamp range.")
    if origin >= HISTORY_END:
        return FINAL_MODELS
    for cutoff, fold in reversed(REPLAY_FOLDS):
        if origin >= cutoff:
            return CV_MODELS / fold
    raise ValueError("Replay predates the first saved CatBoost checkpoint.")


def uses_saved_features(as_of) -> bool:
    origin = pd.Timestamp(as_of)
    return HISTORY_END <= origin and origin + pd.Timedelta(hours=FORECAST_HOURS) <= NOVEMBER[-1]


@cache
def load_catboost(folder: Path, horizon: int) -> CatBoostRegressor:
    path = folder / f"h{horizon}" / "transactions.cbm"
    try:
        return CatBoostRegressor().load_model(str(path))
    except (CatBoostError, OSError) as exc:
        raise Stage6Unavailable(f"CatBoost artifact {folder.name}/h{horizon}/transactions.cbm is unavailable.") from exc


@cache
def _saved_features(horizon: int) -> pd.DataFrame:
    try:
        return pd.read_parquet(FINAL_MODELS / f"static_h{horizon}.parquet")
    except (OSError, ValueError) as exc:
        raise Stage6Unavailable(f"Saved Stage 6 features for +{horizon}h are unavailable.") from exc


@cache
def bank_metadata() -> pd.DataFrame:
    return pd.read_csv(ROOT / "data" / "banks.csv").set_index("bank_id", drop=False)


@cache
def _seed_audit_ids() -> frozenset[str]:
    audit = pd.read_csv(ROOT / "data" / "event_audit_log.csv", usecols=["audit_id"])
    return frozenset(audit.audit_id)


def _buckets(origin, bank, history):
    folder = _model_folder(origin)
    bank_id = bank.bank_id.item()
    saved = uses_saved_features(origin)
    cutoff = min(origin, HISTORY_END)
    if not saved:
        if history is None or history.empty:
            raise Stage6Unavailable(f"Historical telemetry for {bank_id} is unavailable.")
        # The feature code expects a continuous series. Keep absent telemetry as nulls.
        start, end = local_times([HISTORY_START, cutoff])
        hours = pd.date_range(start, end, freq="h").as_unit("ns")
        keys = pd.MultiIndex.from_product([[bank_id], CHANNELS, hours], names=KEY)
        history = history.assign(timestamp_hour=local_times(history.timestamp_hour))
        history = history.set_index(KEY).reindex(keys).reset_index()
    buckets = []
    for first, last, horizon in MODELS.values():
        low, high = origin + pd.to_timedelta([first, last], unit="h")
        if saved:
            static = _saved_features(horizon)
            rows = static.loc[static.bank_id.eq(bank_id) & static.timestamp_hour.between(low, high)]
        else:
            targets = pd.date_range(low, high, freq="h")
            rows = static_features(history, targets, bank, horizon, observed_until=cutoff)
        if len(rows) != len(CHANNELS) * (last - first + 1) or rows.duplicated(KEY).any():
            raise Stage6Unavailable(f"Incomplete Stage 6 features for {bank_id} at +{horizon}h.")
        buckets.append((horizon, rows, load_catboost(folder, horizon)))
    return buckets


def _predict(buckets, timeline, overrides, pending=()):
    pieces = []
    for horizon, rows, model in buckets:
        features = attach_events(rows, timeline, pending=pending, overrides=overrides)
        result = features[KEY + ["reference_tx", "baseline_naive_tx"]].copy()
        try:
            native = model.predict(model_inputs(features, horizon), thread_count=2)
        except CatBoostError as exc:
            raise Stage6Unavailable(f"CatBoost inference failed for +{horizon}h.") from exc
        if native.shape != (len(features), len(QUANTILES)):
            raise Stage6Unavailable(f"Unexpected CatBoost quantile output for +{horizon}h.")
        estimates = postprocess(native * scale(features)[:, None], features.is_closed)
        if not np.isfinite(estimates).all():
            raise Stage6Unavailable(f"Invalid CatBoost estimates for +{horizon}h.")
        result[QUANTILES] = estimates
        pieces.append(result)
    return pd.concat(pieces, ignore_index=True)


def _explain(buckets, timeline, forecast, events, origin, overrides, pending=()):
    explanations = []
    start, end = forecast.timestamp_hour.min().value, forecast.timestamp_hour.max().value
    for event_id, event in events.items():
        if event.end < start or event.start > end:
            continue
        without_event = copy(timeline)
        without_event.versions = {eid: value for eid, value in timeline.versions.items() if eid != event_id}
        reference = _predict(buckets, without_event, overrides, pending)
        changed = ~np.isclose(forecast.p50, reference.p50)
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


def forecast(*, as_of, bank, calendar, declarations, audit, history=None):
    """Build forecasts and event effects from the release or an eligible replay checkpoint."""
    origin = pd.Timestamp(as_of)
    buckets = _buckets(origin, bank, history)
    timeline = EventTimeline(calendar, declarations, audit, bank)
    overrides = set()
    if origin >= HISTORY_END:
        # Live API events use wall-clock dates. Seeded events keep their recorded availability.
        seeded = _seed_audit_ids()
        overrides = {eid for eid, actions in timeline.actions.items()
                     if any(action["audit_id"] not in seeded for action in actions)}
    official = _predict(buckets, timeline, overrides)
    known = {}
    for event_id, versions in timeline.versions.items():
        event = versions[-1] if event_id in overrides and versions else timeline.at(event_id, origin)
        if event is not None:
            known[event_id] = event
    pending = tuple(eid for eid, event in known.items() if event.status == "en_attente")
    proposals = {eid for eid, event in known.items() if event.status == "proposé"}
    scenario = timeline
    if proposals:
        confidence = calendar.set_index("event_id").confidence_level if origin >= HISTORY_END else {}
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
    points["scenario_yhat"] = preview.p50 if preview is not None else np.nan
    return points, explanations
