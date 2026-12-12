"""Event state at the forecast origin (CatBoost ensemble, team model).

Copied from the team's `app/events.py` (preparing-integration branch, 0d8c1ec). Only change: no database
import (the PostgreSQL reader `read_event_timeline` is removed; the backend passes the events as DataFrames).
Events are read in the raw CSV vocabulary (accented French statuses and categories): the backend adapter
`backend/app/services/catboost_forecast.py` translates the database codes before calling the model.
"""

from collections import defaultdict
from dataclasses import dataclass

import numpy as np
import pandas as pd

ZONE = "Africa/Algiers"
CHANNELS = ("TPE", "GAB", "ECOMMERCE", "MOBILE", "GUICHET")

CALENDAR = (
    "jour férié national", "fête religieuse", "Ramadan", "rentrée scolaire",
    "salaires/pensions/prestations", "sport", "soldes et campagnes commerciales",
    "activité touristique", "échéance administrative ou financière",
)
DECLARED = (
    "promotion commerçant", "campagne de souscription", "campagne de factures", "tranche AADL",
    "mise en service d'un service numérique", "maintenance ou incident planifié", "billetterie en ligne",
)
IMPACT = {"faible": 1, "moyen": 2, "élevé": 3}
VISIBILITIES = ("soumis_validation", "publié_immédiatement", "organisation_uniquement")
EVENT_FEATURES = {
    **{f"cal_{i}": category for i, category in enumerate(CALENDAR)},
    **{f"decl_{i}": kind for i, kind in enumerate(DECLARED)},
    "own_declared_count": "Declared event at this bank",
    "external_declared_count": "Public declaration by another bank",
    "confidence_weighted_impact": "Confidence-weighted event impact",
    "has_estimated_event": "Estimated event",
    "is_planned_maintenance": "Planned maintenance",
    "is_ramadan": "Ramadan",
    "hours_to_next_high_impact_event": "Upcoming high-impact event",
    "hours_since_last_high_impact_event": "Recent high-impact event",
    "dominant_cal_category": "Calendar category",
    "dominant_dec_type": "Declared event type",
}
NUMERIC_EVENT_FEATURES = tuple(list(EVENT_FEATURES)[:-2])
HOUR_NS = 3_600_000_000_000
MAX_NS = np.iinfo(np.int64).max
LUNAR_PRIOR = .65
REGIONS = {
    "Centre": ("Centre",), "Ouest": ("Ouest",), "Est": ("Est",),
    "Littoral": ("Centre", "Ouest", "Est"), "Grand Sud": ("Sud",),
}


def local_times(values):
    return pd.DatetimeIndex(pd.to_datetime(values, utc=True)).tz_convert(ZONE).as_unit("ns")


@dataclass(frozen=True, slots=True)
class EventVersion:
    event_id: str
    bank: str | None
    channels: frozenset
    title: str
    kind: str
    status: str
    visibility: str
    impact: int
    confidence: float
    scope: str
    start: int
    end: int
    known_from: int
    known_until: int

    @classmethod
    def from_row(cls, event, known_from, known_until):
        calendar = "event_id" in event
        status = event["validation_status"]
        return cls(
            event["event_id"] if calendar else event["declared_event_id"],
            None if calendar else event["bank_id"],
            frozenset(channel.strip() for channel in event["channels_concerned"].split(",")),
            event["title"], event["category"] if calendar else event["event_type"],
            "en_attente" if status == "créé" else status,
            "calendar" if calendar else event["visibility"],
            IMPACT[event["expected_impact" if calendar else "declared_impact"]],
            float(event["confidence_level"]) if calendar and status == "estimé" else 1.0,
            event["scope"] if calendar else "national",
            pd.Timestamp(event["start_datetime"]).value, pd.Timestamp(event["end_datetime"]).value,
            known_from, known_until,
        )


class EventTimeline:
    def __init__(self, calendar, declared, audit, banks):
        self.banks = banks.set_index("bank_id").to_dict("index")
        changes = defaultdict(list)
        for entry in audit.sort_values(["action_timestamp", "audit_id"]).to_dict("records"):
            changes[entry["entity_id"]].append(entry)
        self.actions = changes
        self.versions = {}
        for frame, id_column in ((calendar, "event_id"), (declared, "declared_event_id")):
            for row in frame.to_dict("records"):
                event_id = row[id_column]
                entries = changes[event_id]
                created = next((action["action_timestamp"] for action in entries if action["action"] == "CREATE"),
                               row.get("declared_at"))
                if created is None:
                    raise ValueError(f"Calendar event {event_id} has no recorded creation time.")
                start_of_knowledge = pd.Timestamp(created).value
                until = MAX_NS
                versions = []
                for change in reversed(entries):
                    if change["action"] == "CREATE":
                        continue
                    at = pd.Timestamp(change["action_timestamp"]).value
                    if at < start_of_knowledge:
                        raise ValueError(f"Event {event_id} has an audit action before creation.")
                    if at < until:
                        versions.append(EventVersion.from_row(row, at, until))
                    field = change["field_changed"]
                    row[field] = change["old_value"]
                    if change["action"] == "CONFIRM_LUNAR":
                        # The historical audit recorded the status, with no prior confidence value.
                        row["confidence_level"] = LUNAR_PRIOR
                    until = at
                if start_of_knowledge < until:
                    versions.append(EventVersion.from_row(row, start_of_knowledge, until))
                self.versions[event_id] = tuple(reversed(versions))

    def at(self, event_id, origin):
        instant = pd.Timestamp(origin).value
        return next((v for v in self.versions[event_id] if v.known_from <= instant < v.known_until), None)

    def features(self, targets, origins, bank, channel, *, pending=(), overrides=()):
        target_ns, origin_ns = targets.asi8, origins.asi8
        n = len(targets)
        values = {name: np.zeros(n, dtype="float32") for name in NUMERIC_EVENT_FEATURES}
        for key in ("hours_to_next_high_impact_event", "hours_since_last_high_impact_event"):
            values[key][:] = 168
        values.update({
            "dominant_cal_category": np.full(n, "none", dtype=object),
            "dominant_dec_type": np.full(n, "none", dtype=object),
            "driver_cal_id": np.full(n, "", dtype=object),
            "driver_dec_id": np.full(n, "", dtype=object),
            "has_proposed_event": np.zeros(n, dtype=bool),
            "pending_whatif": np.zeros(n, dtype=bool),
            "legal_holiday": np.zeros(n, dtype=bool),
            "active_event": np.zeros(n, dtype=bool),
        })
        best_cal, best_decl = np.zeros(n), np.zeros(n)
        bank_meta = self.banks[bank]
        low, high = target_ns.min() - 168 * HOUR_NS, target_ns.max() + 168 * HOUR_NS
        for event_id, versions in self.versions.items():
            forced = event_id in overrides
            for event in versions[-1:] if forced else versions:
                if event.end < low or event.start > high:
                    continue
                in_scope = (origin_ns >= event.known_from) & (origin_ns < event.known_until) if not forced else np.ones(n, dtype=bool)
                if not in_scope.any():
                    continue
                active = in_scope & (target_ns >= event.start) & (target_ns <= event.end)
                calendar = event.bank is None
                own = event.bank == bank
                legal = calendar and event.kind == CALENDAR[0] and event.scope == "national" and event.status == "confirmé"
                if legal:
                    values["legal_holiday"] |= active
                if channel not in event.channels:
                    continue
                if self._is_isolated(event, event_id, own, active, pending, values):
                    continue
                values["active_event"] |= active
                score = event.impact * event.confidence
                if calendar:
                    region = event.scope.split(" (", 1)[0]
                    exposure = sum(bank_meta[f"weight_{r}"] for r in REGIONS[region]) if region in REGIONS else 1
                    score *= exposure
                    values[f"cal_{CALENDAR.index(event.kind)}"] += active * event.confidence
                    values["has_estimated_event"][active & (event.status == "estimé")] = 1
                    values["is_ramadan"][active & (event.kind == "Ramadan")] = 1
                    replace = active & (score > best_cal)
                    best_cal[replace] = score
                    values["dominant_cal_category"][replace] = event.kind
                    values["driver_cal_id"][replace] = event_id
                else:
                    score *= 1 if own else .25
                    values[f"decl_{DECLARED.index(event.kind)}"] += active * (1 if own else .25)
                    values["own_declared_count" if own else "external_declared_count"] += active
                    values["is_planned_maintenance"][active & (event.kind == DECLARED[5])] = 1
                    replace = active & (score > best_decl)
                    best_decl[replace] = score
                    values["dominant_dec_type"][replace] = event.kind
                    values["driver_dec_id"][replace] = event_id
                values["confidence_weighted_impact"] += active * score
                if event.impact == 3:
                    for key, distance in (
                        ("hours_to_next_high_impact_event", (event.start - target_ns) / HOUR_NS),
                        ("hours_since_last_high_impact_event", (target_ns - event.end) / HOUR_NS),
                    ):
                        proximity = np.where(active, 0, np.where(in_scope & (distance >= 0), distance, 168))
                        np.minimum(values[key], proximity, out=values[key])
        return pd.DataFrame(values)

    @staticmethod
    def _is_isolated(event, event_id, own, active, pending, values):
        if event.bank is None:
            if event.status == "proposé":
                values["has_proposed_event"] |= active
            return event.status not in ("confirmé", "estimé")
        if event.visibility == "organisation_uniquement" and not own:
            return True
        if event.status == "en_attente" and own:
            values["pending_whatif"] |= active
        return event.status != "approuvé" and not (event.status == "en_attente" and own and event_id in pending)
