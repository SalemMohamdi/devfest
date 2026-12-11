"""Serve the released Stage 6 models through the backend's hourly forecast contract.

Set FORECAST_MODEL=stage6 and STAGE6_PROJECT_DIR to the devfest-model checkout.
Use the Stage 6 artifacts under models/final and install catboost and
psycopg[binary,pool] in the backend environment.
"""

import sys
from copy import copy
from dataclasses import replace
from functools import lru_cache
from importlib import import_module
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import numpy as np
import pandas as pd

from ml.config import CHANNELS, HISTORY_END, MODELS

RELEASE_ORIGIN = HISTORY_END.to_pydatetime()
MODEL_VERSION = "stage6_catboost_lightgbm_cqr"
QUANTILES = ["p10", "p50", "p90", "p99"]


class Stage6Unavailable(RuntimeError):
    """The configured Stage 6 checkout or its release assets cannot be loaded."""


def _import_source_app(root: Path) -> None:
    entry = root / "app" / "__init__.py"
    if not entry.is_file():
        raise Stage6Unavailable("STAGE6_PROJECT_DIR must contain the devfest-model app package.")
    loaded = sys.modules.get("app")
    if loaded is not None:
        location = getattr(loaded, "__file__", None)
        if not location or Path(location).resolve() != entry:
            raise Stage6Unavailable("Another top-level app package is already loaded.")
        return
    spec = spec_from_file_location("app", entry, submodule_search_locations=[str(entry.parent)])
    module = module_from_spec(spec)
    sys.modules["app"] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        del sys.modules["app"]
        raise


@lru_cache(maxsize=1)
def load_runtime(project_dir: str):
    if not project_dir.strip():
        raise Stage6Unavailable("Set STAGE6_PROJECT_DIR to the devfest-model checkout.")
    root = Path(project_dir).expanduser().resolve()
    try:
        _import_source_app(root)
        return Stage6Runtime(root)
    except Stage6Unavailable:
        raise
    except Exception as exc:
        raise Stage6Unavailable("Check the Stage 6 release files and Python dependencies.") from exc


class Stage6Runtime:
    def __init__(self, root: Path):
        self.events = import_module("app.events")
        features = import_module("app.features")
        inference = import_module("app.inference_service")
        if features.HISTORY_END != HISTORY_END:
            raise Stage6Unavailable("The Stage 6 bundle and backend demo clock use different cutoffs.")
        self.attach_events = features.attach_events
        self.engine = inference.InferenceService(root / "models" / "final")
        seed_audit = pd.read_csv(root / "data" / "event_audit_log.csv", usecols=["audit_id"])
        self.seed_audit_ids = frozenset(seed_audit.audit_id)

    def _buckets(self, bank_id, origin):
        buckets = []
        for first, last, horizon in MODELS.values():
            low, high = origin + pd.to_timedelta([first, last], unit="h")
            static = self.engine.static[horizon]
            rows = static.loc[static.bank_id.eq(bank_id) & static.timestamp_hour.between(low, high)]
            if (len(rows) != len(CHANNELS) * (last - first + 1)
                    or rows.duplicated(["channel", "timestamp_hour"]).any()):
                raise Stage6Unavailable(f"The Stage 6 snapshot is incomplete for {bank_id} at +{horizon}h.")
            buckets.append((horizon, rows))
        return buckets

    def _predict(self, buckets, timeline, overrides, pending=()):
        pieces = []
        for horizon, rows in buckets:
            features = self.attach_events(rows, timeline, pending=pending, overrides=overrides)
            result = features[["bank_id", "channel", "timestamp_hour", "reference_tx", "baseline_naive_tx"]].copy()
            result[QUANTILES] = self.engine.models[horizon].predictions(features)
            pieces.append(result)
        return pd.concat(pieces, ignore_index=True)

    def forecast(self, *, as_of, banks, calendar, declarations, audit):
        """Return forecast points and event effects for a bank-scoped event history."""
        origin = pd.Timestamp(as_of)
        if origin != HISTORY_END:
            raise ValueError("The Stage 6 release uses the 31 October 2026 forecast origin.")
        buckets = self._buckets(banks.bank_id.item(), origin)
        timeline = self.events.EventTimeline(calendar, declarations, audit, banks)
        # API edits happen after the fixed demo clock. Seeded actions keep their original availability.
        overrides = {eid for eid, actions in timeline.actions.items()
                     if any(action["audit_id"] not in self.seed_audit_ids for action in actions)}
        official = self._predict(buckets, timeline, overrides)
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
                eid: tuple(replace(version, status="estimé", confidence=float(confidence[eid]))
                           if version.status == "proposé" else version for version in versions)
                if eid in proposals else versions for eid, versions in timeline.versions.items()
            }
        preview = self._predict(buckets, scenario, overrides, pending) if pending or proposals else None
        # Use the forecast series stored on the run for the matching event explanation.
        published = {eid: event for eid, event in known.items()
                     if event.status in ("confirmé", "estimé", "approuvé")}
        explanations = self._explain(buckets, timeline, official, published, origin, overrides)
        if preview is not None:
            scenario_events = {eid: known[eid] for eid in (*pending, *sorted(proposals))}
            explanations += self._explain(buckets, scenario, preview, scenario_events, origin, overrides, pending)

        points = official.rename(columns={
            "timestamp_hour": "ts", "baseline_naive_tx": "baseline", "reference_tx": "normal",
            "p10": "lo", "p50": "yhat", "p90": "hi",
        }).drop(columns="p99")
        points["lead"] = ((points.ts - origin).dt.total_seconds() // 3600).astype(int)
        points["scenario_yhat"] = preview.p50 if preview is not None else np.nan
        return points, explanations

    def _explain(self, buckets, timeline, forecast, events, origin, overrides, pending=()):
        explanations = []
        start, end = forecast.timestamp_hour.min().value, forecast.timestamp_hour.max().value
        for event_id, event in events.items():
            if event.end < start or event.start > end:
                continue
            without_event = copy(timeline)
            without_event.versions = {eid: value for eid, value in timeline.versions.items() if eid != event_id}
            reference = self._predict(buckets, without_event, overrides, pending)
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
