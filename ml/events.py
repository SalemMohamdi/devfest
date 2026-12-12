"""Audited event availability and hourly calendar exposure for the ML pipeline."""
from dataclasses import dataclass
from itertools import groupby
import json
import re
import unicodedata

import numpy as np
import pandas as pd

from ml.config import (
    CALENDAR_CATEGORY_GROUPS, CHANNELS, EFFECT_GROUPS, EVENT_AFTER_HOURS,
    EVENT_BEFORE_HOURS, IMPACT_ORDER, KEY, REGION_WEIGHTS, algiers_time, algiers_times,
)

EVENT_COLUMNS = (
    "event_id", "source", "bank_id", "title", "category", "effect_group", "start", "end",
    "scope", "channels", "impact", "status", "visibility", "confidence", "created_at",
    "updated_at", "validated_at", "validated_by",
)
EVENT_FEATURES = (
    *(f"event_{group}" for group in EFFECT_GROUPS),
    "event_count", "event_max_impact", "event_mean_confidence", "event_mean_region_weight",
    "event_mean_status_weight", "event_uncertainty", "event_hours_since_start", "event_hours_until_end",
    "event_hours_before_next", "event_hours_since_end",
    *(f"event_before_{hours}h" for hours in EVENT_BEFORE_HOURS),
    *(f"event_after_{hours}h" for hours in EVENT_AFTER_HOURS),
)
ENTITY_SOURCE = {"calendar_event": "calendar", "declared_event": "declared"}
FIELD_ALIASES = {
    "validation_status": "status", "start_datetime": "start", "end_datetime": "end",
    "expected_impact": "impact", "declared_impact": "impact", "channels_concerned": "channels",
    "confidence_level": "confidence", "event_type": "category",
}
REVISED_FIELDS = {
    "status", "start", "end", "impact", "title", "category", "scope", "channels", "visibility", "confidence",
}
CODES = {"status": {
    "confirmé": "confirme", "estimé": "estime", "proposé": "propose", "approuvé": "approuve",
    "rejeté": "rejete", "en_attente": "en_attente", "créé": "cree",
}, "impact": {"faible": "faible", "moyen": "moyen", "élevé": "eleve"}, "visibility": {
    "public": "public", "publié_immédiatement": "publie_immediatement", "soumis_validation": "soumis_validation",
    "organisation_uniquement": "organisation_uniquement",
}}
CALENDAR_STATUS = {"confirme", "estime", "propose"}
DECLARED_STATUS = {"cree", "en_attente", "approuve", "rejete"}
HOUR_NS = 3_600_000_000_000


def _slug(value):
    text = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", text).strip("_")


def _is_missing(value):
    return value is None or bool(pd.isna(value))


def _field_value(field, value):
    if field == "channels":
        if isinstance(value, str):
            value = json.loads(value) if value.startswith("[") else value.split(",")
        if isinstance(value, (tuple, list)):
            channels = tuple(dict.fromkeys(item.strip() for item in value))
            if not channels or not set(channels) <= set(CHANNELS):
                raise ValueError(f"Invalid event channels: {channels}")
            return channels
    if _is_missing(value):
        return None
    if field in {"start", "end", "created_at", "updated_at", "validated_at"}:
        return algiers_time(value)
    if field == "confidence":
        confidence = float(value)
        if not 0 <= confidence <= 1:
            raise ValueError("Event confidence must be between 0 and 1")
        return confidence
    if field in CODES:
        codes = CODES[field]
        normalized = codes.get(value, value)
        if normalized not in codes.values():
            raise ValueError(f"Unknown event {field}: {value!r}")
        return normalized
    return value


def _canonical_events(events):
    records = []
    seen = set()
    for raw in events.to_dict("records"):
        row = {field: _field_value(field, raw.get(field)) for field in EVENT_COLUMNS}
        key = (row["source"], row["event_id"])
        if key in seen or not row["event_id"] or row["source"] not in ENTITY_SOURCE.values():
            raise ValueError(f"Invalid or duplicate event identity: {key}")
        seen.add(key)
        statuses = CALENDAR_STATUS if row["source"] == "calendar" else DECLARED_STATUS
        if row["status"] is not None and row["status"] not in statuses:
            raise ValueError(f"Invalid status for {row['source']}: {row['status']}")
        if (row["source"] == "calendar") != (row["bank_id"] is None):
            raise ValueError(f"Invalid bank for {key}")
        if row["start"] is not None and row["end"] is not None and row["end"] < row["start"]:
            raise ValueError(f"Event ends before it starts: {key}")
        records.append(row)
    return records


def normalize_events(calendar: pd.DataFrame, declared: pd.DataFrame) -> pd.DataFrame:
    """Convert student CSV events to the same fields as the SQL events table."""
    central = calendar.rename(columns={
        "start_datetime": "start", "end_datetime": "end", "channels_concerned": "channels",
        "expected_impact": "impact", "validation_status": "status", "confidence_level": "confidence",
    }).assign(source="calendar", bank_id=None, visibility="public")
    local = declared.rename(columns={
        "declared_event_id": "event_id", "event_type": "category", "start_datetime": "start",
        "end_datetime": "end", "channels_concerned": "channels", "declared_impact": "impact",
        "validation_status": "status", "declared_at": "created_at",
    }).assign(source="declared", scope="national")
    # Canonicalize separately so nullable columns absent in either source stay explicit.
    return pd.DataFrame([*_canonical_events(central), *_canonical_events(local)], columns=EVENT_COLUMNS)


def map_effect_group(category: str, title: str = "", effect_group: str | None = None) -> str | None:
    """Resolve calendar categories, including the title-sensitive groups in §3.6."""
    if effect_group in EFFECT_GROUPS:
        return effect_group
    if not category:
        return None
    key = _slug(category)
    label = _slug(title or "")
    if key == "fete_religieuse":
        if label.startswith("pre_aid"):
            return "pre_eid"
        if label.startswith("aid"):
            return "eid_day"
        return "religious_minor"
    if key == "salaires_pensions_prestations":
        return "pensions" if "pension" in label else "pay_period"
    return CALENDAR_CATEGORY_GROUPS.get(key)


@dataclass(frozen=True)
class _Version:
    event: dict
    starts: pd.Timestamp
    stops: pd.Timestamp | None


def _indexed_audit(audit, keys):
    index = {}
    for raw in audit.to_dict("records"):
        key = (ENTITY_SOURCE.get(raw["entity_type"], raw["entity_type"]), raw["entity_id"])
        if key not in keys:
            continue
        field = FIELD_ALIASES.get(raw.get("field_changed"), raw.get("field_changed"))
        if field not in REVISED_FIELDS and raw["action"] != "CREATE":
            continue
        row = {**raw, "field": field, "time": algiers_time(raw["action_timestamp"])}
        if field in REVISED_FIELDS:
            row["old"] = _field_value(field, raw.get("old_value"))
            row["new"] = _field_value(field, raw.get("new_value"))
        index.setdefault(key, []).append(row)
    return {key: sorted(rows, key=lambda row: (row["time"], row["audit_id"])) for key, rows in index.items()}


class EventHistory:
    """Compile final rows and their audit once for any number of forecast origins.

    `issues` records gaps or conflicts that force a conservative historical exclusion.
    Event inputs must already be authorized by the caller.
    """

    def __init__(self, events: pd.DataFrame, audit: pd.DataFrame | None = None):
        records = _canonical_events(events)
        keys = {(event["source"], event["event_id"]) for event in records}
        index = _indexed_audit(audit, keys) if audit is not None else {}
        self.issues = []
        self.versions = tuple(version for event in records for version in self._compile(
            event, index.get((event["source"], event["event_id"]), ())))

    def _issue(self, event, field, reason):
        self.issues.append({"event_id": event["event_id"], "field": field, "reason": reason})

    def _compile(self, event, rows):
        first_creation = next((row["time"] for row in rows if row["action"] == "CREATE"), None)
        start_candidates = [date for date in (event["created_at"], first_creation) if date is not None]
        if not start_candidates:
            self._issue(event, "created_at", "missing_creation_time")
            return
        created = max(start_candidates)
        latest = event["updated_at"]
        if not rows or (latest is not None and latest > rows[-1]["time"]):
            # A current snapshot whose latest change has no supporting audit is usable only
            # after that change, with the same guard for a recorded declaration decision.
            known = max(date for date in (created, latest, event["validated_at"]) if date is not None)
            if known > created:
                self._issue(event, "updated_at", "historical_changes_unavailable")
            yield _Version({**event, "created_at": created, "updated_at": known}, known, None)
            return

        changes = {}
        for row in rows:
            if row["field"] in REVISED_FIELDS:
                changes.setdefault(row["field"], []).append(row)
        state = {**event, "created_at": created}
        bad_final = set()
        for field, updates in changes.items():
            first, last = updates[0], updates[-1]
            state[field] = None if first["action"] == "CREATE" else first["old"]
            if last["new"] != event[field]:
                bad_final.add(last["audit_id"])
                self._issue(event, field, "final_value_conflicts_with_audit")
        # The source provides the final lunar confidence only. Preserve the earlier
        # estimate's status without copying a future confidence into the replay.
        unknown_confidence = "confidence" not in changes and any(
            row["field"] == "status" and row["old"] == "estime" and row["new"] == "confirme" for row in rows)
        if unknown_confidence:
            state["confidence"] = None
            self._issue(event, "confidence", "historical_estimate_confidence_unrecorded")

        if event["source"] == "declared" and "status" in changes:
            state.update(validated_at=None, validated_by=None)
            final_status = changes["status"][-1]
            if (event["validated_at"] is not None and final_status["action"] in {"APPROVE", "REJECT"}
                    and event["validated_at"] > final_status["time"]):
                rows = [{**row, "time": event["validated_at"]} if row is final_status else row for row in rows]
                rows.sort(key=lambda row: (row["time"], row["audit_id"]))

        lower = created
        for timestamp, updates in groupby(rows, key=lambda row: row["time"]):
            upper = max(timestamp, created)
            if lower < upper:
                yield _Version({**state, "updated_at": lower}, lower, upper)
            for row in updates:
                field = row["field"]
                if field not in REVISED_FIELDS:
                    continue
                previous = state[field]
                if row["action"] != "CREATE" and previous is not None and previous != row["old"]:
                    state[field] = None
                    self._issue(event, field, "audit_chain_conflict")
                    continue
                state[field] = None if row["audit_id"] in bad_final else row["new"]
                if field == "status" and state[field] is not None and row["action"] in {"APPROVE", "REJECT"}:
                    state.update(validated_at=timestamp, validated_by=row.get("actor_user_id"))
            lower = upper
        yield _Version({**state, "updated_at": lower}, lower, None)

    def snapshot(self, as_of: pd.Timestamp) -> pd.DataFrame:
        origin = algiers_time(as_of)
        rows = [version.event for version in self.versions
                if version.starts <= origin and (version.stops is None or origin < version.stops)]
        return pd.DataFrame(rows, columns=EVENT_COLUMNS)


def snapshot_events(events_df: pd.DataFrame, audit_df: pd.DataFrame, as_of: pd.Timestamp) -> pd.DataFrame:
    """Return event versions available at the specified origin, with typed dates and ASCII status."""
    return EventHistory(events_df, audit_df).snapshot(as_of)


def _target_arrays(target_hours, as_of):
    if target_hours[KEY].isna().any().any() or target_hours.duplicated(KEY).any():
        raise ValueError("Event matrix targets must have unique hourly series keys")
    target = algiers_times(target_hours.ts)
    if not target.eq(target.dt.floor("h")).all() or not target_hours.channel.isin(CHANNELS).all():
        raise ValueError("Invalid event matrix target channel or hour")
    if isinstance(as_of, pd.Series):
        if not as_of.index.equals(target_hours.index):
            raise ValueError("The per-row origins must share the target row index")
        origins = algiers_times(as_of).astype("int64").to_numpy()
    else:
        origins = np.full(len(target), algiers_time(as_of).value, dtype=np.int64)
    return target.astype("int64").to_numpy(), origins


def _matching_rows(version, target, origins, channels, margin_start=0, margin_end=0):
    event = version.event
    if not event["channels"] or event["start"] is None or event["end"] is None or event["end"] < event["start"]:
        return np.empty(0, dtype=np.intp)
    start = event["start"].floor("h").value - margin_start * HOUR_NS
    end = event["end"].floor("h").value + margin_end * HOUR_NS
    mask = (target >= start) & (target <= end) & (origins >= version.starts.value)
    if version.stops is not None:
        mask &= origins < version.stops.value
    indices = np.flatnonzero(mask)
    return indices[np.isin(channels[indices], event["channels"])]


def _bank_weights(banks, bank_ids, scope):
    location = _slug((scope or "").split("(")[0])
    if location == "national":
        return np.ones(len(bank_ids), dtype=np.float32)
    column = REGION_WEIGHTS.get(location)
    if column is None or column not in banks:
        return np.zeros(len(bank_ids), dtype=np.float32)
    selected = pd.to_numeric(banks[column].reindex(bank_ids)).to_numpy(dtype=np.float32, na_value=0)
    if np.any(~np.isfinite(selected) | (selected < 0) | (selected > 1)):
        raise ValueError(f"Invalid regional weights: {column}")
    return selected


def _calendar_weight(event, scenario):
    if event["status"] == "confirme":
        return 1.0
    if event["status"] == "estime" or (scenario and event["status"] == "propose"):
        return event["confidence"] or 0.0
    return 0.0


def build_event_matrix(events_df, banks_df, target_hours, as_of, *, audit=None, scenario=False):
    """Return calendar exposure on the target rows, aligned to their existing index.

    A scalar as_of is one forecast origin. A Series allows a distinct audited cutoff
    per target during training. A compiled EventHistory may be reused across buckets.
    """
    target, origins = _target_arrays(target_hours, as_of)
    history = events_df if isinstance(events_df, EventHistory) else EventHistory(events_df, audit)
    channels = target_hours.channel.to_numpy()
    bank_ids = target_hours.bank_id.to_numpy()
    banks = banks_df.rename(columns=str.lower).set_index("bank_id")
    if banks.index.has_duplicates or not set(bank_ids) <= set(banks.index):
        raise ValueError("Event matrix requires a metadata row for each target bank")

    count = np.zeros(len(target), dtype=np.uint16)
    maximum = np.zeros(len(target), dtype=np.uint8)
    columns = {f"event_{group}": np.zeros(len(target), dtype=np.float32) for group in EFFECT_GROUPS}
    proximity = ("event_hours_since_start", "event_hours_until_end", "event_hours_before_next", "event_hours_since_end")
    columns.update({name: np.full(len(target), np.inf, dtype=np.float32) for name in proximity})
    averages = ("event_mean_confidence", "event_mean_region_weight", "event_mean_status_weight")
    columns.update({name: np.zeros(len(target), dtype=np.float32) for name in (*averages, "event_uncertainty")})

    for version in history.versions:
        event = version.event
        if event["source"] != "calendar":
            continue
        status_weight = _calendar_weight(event, scenario)
        group = map_effect_group(event["category"], event["title"], event["effect_group"])
        if not status_weight or group is None:
            continue
        idx = _matching_rows(version, target, origins, channels, max(EVENT_BEFORE_HOURS), max(EVENT_AFTER_HOURS))
        if not len(idx):
            continue
        weights = _bank_weights(banks, bank_ids[idx], event["scope"])
        covered = weights > 0
        idx, weights = idx[covered], weights[covered]
        since = (target[idx] - event["start"].floor("h").value) / HOUR_NS
        until = (event["end"].floor("h").value - target[idx]) / HOUR_NS
        mask = (since >= 0) & (until >= 0)
        active = idx[mask]
        confidence = event["confidence"] if event["confidence"] is not None else status_weight

        columns[f"event_{group}"][active] += weights[mask] * status_weight
        count[active] += 1
        maximum[active] = np.maximum(maximum[active], IMPACT_ORDER.get(event["impact"], 0))
        for name, value in zip(averages, (confidence, weights[mask], status_weight)):
            columns[name][active] += value
        columns["event_uncertainty"][active] = np.maximum(columns["event_uncertainty"][active],
                                                         1 - status_weight)
        for name, rows, distance in (
            (proximity[0], active, since[mask]), (proximity[1], active, until[mask]),
            (proximity[2], idx[since < 0], -since[since < 0]),
            (proximity[3], idx[until < 0], -until[until < 0]),
        ):
            columns[name][rows] = np.minimum(columns[name][rows], distance)

    for name in averages:
        np.divide(columns[name], count, out=columns[name], where=count > 0)
    for name in proximity:
        columns[name][np.isinf(columns[name])] = np.nan
    for prefix, distance, widths in (("before", proximity[2], EVENT_BEFORE_HOURS),
                                     ("after", proximity[3], EVENT_AFTER_HOURS)):
        for hours in widths:
            columns[f"event_{prefix}_{hours}h"] = (columns[distance] <= hours).astype(np.uint8)
    columns.update(event_count=count, event_max_impact=maximum)
    return pd.DataFrame({name: columns[name] for name in EVENT_FEATURES}, index=target_hours.index)


def declared_event_matches(events_df, target_hours, as_of, *, audit=None, scenario=False,
                           before_hours=0, after_hours=0):
    """Yield each known declaration version and its matching positional rows."""
    target, origins = _target_arrays(target_hours, as_of)
    history = events_df if isinstance(events_df, EventHistory) else EventHistory(events_df, audit)
    channels = target_hours.channel.to_numpy()
    bank_ids = target_hours.bank_id.to_numpy()
    for version in history.versions:
        event = version.event
        if event["source"] != "declared":
            continue
        approved = event["status"] == "approuve" and event["validated_at"] is not None
        if not approved and not (scenario and event["status"] == "en_attente"):
            continue
        rows = _matching_rows(version, target, origins, channels, before_hours, after_hours)
        rows = rows[bank_ids[rows] == event["bank_id"]]
        if approved:
            rows = rows[origins[rows] >= event["validated_at"].value]
        if len(rows):
            yield event, rows


def declared_event_mask(events_df, target_hours, as_of, *, audit=None, scenario=False):
    """Separate declaration windows for target filtering and future uplift."""
    active = np.zeros(len(target_hours), dtype=bool)
    for _, rows in declared_event_matches(events_df, target_hours, as_of, audit=audit, scenario=scenario):
        active[rows] = True
    return pd.Series(active, index=target_hours.index, name="declared_event_active")
