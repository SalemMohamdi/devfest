"""Read existing declarations that overlap a proposed period and channel."""

from collections.abc import Sequence
from datetime import datetime
from typing import Literal, TypedDict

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


class EventSource(TypedDict):
    type: Literal["event"]
    id: str
    bank_id: str | None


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
    return {"type": "event", "id": event["event_id"], "bank_id": event["bank_id"]}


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
