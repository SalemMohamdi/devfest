"""Read existing declarations that overlap a proposed period and channel."""

import re
from collections.abc import Sequence
from datetime import datetime
from typing import Literal, NotRequired, TypedDict

from .formatting import CHANNEL_NAMES, algiers_time, period_label


class VisibleEvent(TypedDict):
    event_id: str
    title: str
    bank_id: str | None
    source: str
    status: str
    start: str
    end: str
    channels: list[str]
    category: NotRequired[str]
    confidence: NotRequired[float | None]


class EventSource(TypedDict):
    type: Literal["event"]
    id: str
    bank_id: str | None
    title: str
    start: str


class EventOverlap(TypedDict):
    event_id: str
    title: str
    start: str
    end: str
    shared_channels: list[str]


class OverlapAnswer(TypedDict):
    status: Literal["ok", "no_overlap", "unavailable"]
    answer: str
    events: list[EventOverlap]
    sources: list[EventSource]


def event_source(event: VisibleEvent) -> EventSource:
    return {"type": "event", "id": event["event_id"], "bank_id": event["bank_id"],
            "title": event["title"], "start": event["start"]}


def event_matches_selection(event: VisibleEvent, bank_id: str, channel: str) -> bool:
    if event["source"] == "calendar":
        scoped = event["bank_id"] is None
    else:
        scoped = event["bank_id"] is not None and (bank_id == "ALL" or event["bank_id"] == bank_id)
    return scoped and (channel == "ALL" or channel in event["channels"])


def events_at(
    visible_events: Sequence[VisibleEvent], bank_id: str, channel: str, hour: datetime
) -> list[VisibleEvent]:
    matches = []
    for event in visible_events:
        if not event_matches_selection(event, bank_id, channel):
            continue
        try:
            if algiers_time(event["start"]) <= hour <= algiers_time(event["end"]):
                matches.append(event)
        except ValueError:
            continue
    return matches


class DateHint(TypedDict):
    status: Literal["ok", "conflict", "unavailable"]
    answer: str
    calendar_status_hint: Literal["estime"] | None
    day_of_month: int | None
    candidate_days: list[int]
    sources: list[EventSource]


_APPROXIMATE = re.compile(r"\b(?:vers le|autour du|aux alentours du|environ le|à confirmer)\b", re.IGNORECASE)
_DAY = re.compile(r"\b(?:le|du)\s+(\d{1,2})(?:er)?\b", re.IGNORECASE)


def interpret_event_date(text: str) -> DateHint:
    """Identify an indicative day in French as a hint for a calendar draft."""
    days = list(dict.fromkeys(int(day) for day in _DAY.findall(text))) if _APPROXIMATE.search(text) else []
    result: DateHint = {
        "status": "unavailable",
        "answer": "Précisez le jour, le mois et les horaires de l’événement.",
        "calendar_status_hint": None,
        "day_of_month": None,
        "candidate_days": [],
        "sources": [],
    }
    if not days or any(day < 1 or day > 31 for day in days):
        return result

    result["calendar_status_hint"] = "estime"
    result["candidate_days"] = days
    if len(days) > 1:
        result["status"] = "conflict"
        result["answer"] = "Plusieurs jours sont mentionnés. Précisez la date de début et la durée."
    else:
        result["status"] = "ok"
        result["day_of_month"] = days[0]
        result["answer"] = f"Jour indicatif le {days[0]}. Date estimée pour le brouillon. Confirmez le mois et les horaires."
    return result


def find_event_overlaps(
    visible_events: Sequence[VisibleEvent] | None,
    *,
    authorized_bank_id: str,
    start: str,
    end: str,
    channels: Sequence[str],
) -> OverlapAnswer:
    """Find possible overlaps with existing, visible declarations in the selected bank."""
    unavailable: OverlapAnswer = {
        "status": "unavailable",
        "answer": "Le chevauchement des déclarations ne peut pas être vérifié pour ce périmètre.",
        "events": [],
        "sources": [],
    }
    if visible_events is None or authorized_bank_id == "ALL" or not channels:
        return unavailable

    selected_channels = set(channels)
    matches: list[tuple[datetime, datetime, VisibleEvent, list[str]]] = []
    try:
        window_start, window_end = algiers_time(start), algiers_time(end)
        if window_end <= window_start:
            return unavailable
        for event in visible_events:
            if event["bank_id"] != authorized_bank_id or event["source"] != "declared" or event["status"] == "rejete":
                continue
            shared = sorted(selected_channels.intersection(event["channels"]))
            if not shared:
                continue
            event_start, event_end = algiers_time(event["start"]), algiers_time(event["end"])
            if event_start <= window_end and window_start <= event_end:
                matches.append((event_start, event_end, event, shared))
    except ValueError:
        return unavailable

    if not matches:
        return {
            "status": "no_overlap",
            "answer": "Aucune déclaration visible ne chevauche cette période sur les canaux sélectionnés.",
            "events": [],
            "sources": [],
        }

    matches.sort(key=lambda match: (match[0], match[2]["event_id"]))
    answer = [f"Chevauchements possibles pour {authorized_bank_id} (heure d’Alger)."]
    events: list[EventOverlap] = []
    sources: list[EventSource] = []
    for event_start, event_end, event, shared in matches:
        channel_labels = ", ".join(CHANNEL_NAMES.get(channel, channel) for channel in shared)
        answer.append(f"- {event['title']} {period_label(event_start, event_end)} · {channel_labels}.")
        events.append({
            "event_id": event["event_id"],
            "title": event["title"],
            "start": event["start"],
            "end": event["end"],
            "shared_channels": shared,
        })
        sources.append(event_source(event))
    return {"status": "ok", "answer": "\n".join(answer), "events": events, "sources": sources}
