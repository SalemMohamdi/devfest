"""Explain saved alerts and prepare a read-only operations brief."""

import re
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Literal, TypedDict

from .events import EventSource, VisibleEvent, event_source
from .forecasts import ForecastAnswer, ForecastEffect, ForecastSnapshot, ForecastSource, forecast_source
from .formatting import algiers_time, period_label, scope_label, signed_label

PRIORITY_ORDER = {"haute": 0, "moyenne": 1, "basse": 2}
HORIZON_LABELS = {"1h": "+1 h", "24h": "+24 h", "168h": "+7 jours"}
STATUS_LABELS = {"nouvelle": "Nouvelle", "prise_en_compte": "Prise en compte", "remplacee": "Remplacée"}
COUNTED_EVENT_STATUSES = {"confirme", "estime", "approuve"}


class PeakWindow(TypedDict):
    bank_id: str
    channel: str | None
    start: str
    end: str
    priority: str
    horizon: str
    reason: str
    suggested_action: str


class AlertSnapshot(PeakWindow):
    alert_id: str
    run_id: str
    status: str
    linked_event_ids: list[str]


class AlertSource(TypedDict):
    type: Literal["alert"]
    id: str
    bank_id: str


class AlertAnswer(TypedDict):
    status: Literal["ok", "no_alerts", "unavailable"]
    answer: str
    sources: list[AlertSource | EventSource | ForecastSource]


def _in_scope(alert: AlertSnapshot, bank_id: str) -> bool:
    return bank_id == "ALL" or alert["bank_id"] == bank_id


def _alert_source(alert: AlertSnapshot) -> AlertSource:
    return {"type": "alert", "id": alert["alert_id"], "bank_id": alert["bank_id"]}


def _alert_description(alert: PeakWindow, start: datetime, end: datetime) -> str:
    label = scope_label(alert["bank_id"], alert["channel"] or "ALL")
    horizon = HORIZON_LABELS.get(alert["horizon"], alert["horizon"])
    # Linked titles and IDs in the saved reason may have different visibility today.
    reason = re.split(r"\s*;\s*lié à(?=\s|:|$)", alert["reason"], maxsplit=1, flags=re.IGNORECASE)[0]
    reason = reason.strip().rstrip(".").replace(" vs niveau habituel", " par rapport au niveau habituel")
    reason = re.sub(r"(?<=\d)\.(?=\d)", ",", reason.replace(" ; ", ". "))
    action = alert["suggested_action"].strip().rstrip(".")
    answer = (
        f"Pic de volume attendu pour {label} {period_label(start, end)} (heure d’Alger). "
        f"Priorité {alert['priority']} et horizon {horizon}."
    )
    if reason:
        answer += f" {reason}."
    if action:
        answer += f" Vérification suggérée — {action}."
    return answer


def explain_calculated_peak(alert: PeakWindow, forecast: ForecastSnapshot) -> ForecastAnswer:
    """Describe a forecast-only peak while the bank has no saved run to cite."""
    source = forecast_source(forecast)
    if source is None or (source["bank_id"], source["channel"]) != (alert["bank_id"], alert["channel"] or "ALL"):
        return {"status": "unavailable", "answer": "Prévision indisponible pour ce pic.", "sources": []}
    start, end = algiers_time(alert["start"]), algiers_time(alert["end"])
    source["ts"] = alert["start"]
    return {"status": "ok", "answer": _alert_description(alert, start, end), "sources": [source]}


def _signed_percent(value: float) -> str:
    return f"{signed_label(value)} %"


def explain_alert(
    alert: AlertSnapshot | None,
    *,
    authorized_bank_id: str,
    visible_events: Sequence[VisibleEvent] = (),
    forecast: ForecastSnapshot | None = None,
) -> AlertAnswer:
    """Cite visible linked events and any effects from the alert's saved forecast run."""
    unavailable: AlertAnswer = {"status": "unavailable", "answer": "Alerte indisponible pour ce périmètre.", "sources": []}
    if alert is None or not _in_scope(alert, authorized_bank_id):
        return unavailable
    try:
        start, end = algiers_time(alert["start"]), algiers_time(alert["end"])
    except ValueError:
        return unavailable

    description = _alert_description(alert, start, end)
    description += f" Statut « {STATUS_LABELS.get(alert['status'], alert['status'])} »."
    paragraphs = [description]
    sources: list[AlertSource | EventSource | ForecastSource] = [_alert_source(alert)]
    bank_id = alert["bank_id"]
    events_by_id = {
        event["event_id"]: event
        for event in visible_events
        if event["bank_id"] == bank_id or (event["source"] == "calendar" and event["bank_id"] is None)
    }
    effects: dict[str, ForecastEffect] = {}
    run_source = None
    if forecast is not None and forecast["run_id"] == alert["run_id"] and forecast["bank_id"] == bank_id:
        run_source = forecast_source(forecast)
        if run_source is not None:
            effects = {
                effect["event_id"]: effect
                for effect in forecast.get("explanations", [])
                if effect.get("bank_id", bank_id) == bank_id and effect["status"] in COUNTED_EVENT_STATUSES
            }

    cited_effect = False
    for event_id in dict.fromkeys(alert["linked_event_ids"]):
        event = events_by_id.get(event_id)
        if event is None:
            continue
        text = f"Événement lié — {event['title']}."
        sources.append(event_source(event))
        effect = effects.get(event_id)
        if effect is not None:
            text += f" Effet estimé de {_signed_percent(effect['effect_pct'])} sur les heures et canaux de cet événement."
            lo, hi = effect.get("effect_lo_pct"), effect.get("effect_hi_pct")
            if lo is not None and hi is not None:
                text += f" Fourchette d’effet de {_signed_percent(lo)} à {_signed_percent(hi)}."
            cited_effect = True
        paragraphs.append(text)

    if cited_effect and run_source is not None:
        sources.append(run_source)
    return {"status": "ok", "answer": "\n\n".join(paragraphs), "sources": sources}


def summarize_alerts(
    alerts: Sequence[AlertSnapshot] | None,
    *,
    authorized_bank_id: str,
    as_of: str,
    hours: int = 24,
    limit: int | None = None,
) -> AlertAnswer:
    """Summarize new alerts that overlap the requested window, ordered by priority and time."""
    unavailable: AlertAnswer = {
        "status": "unavailable",
        "answer": "Brief de relève indisponible pour ce périmètre et cette période.",
        "sources": [],
    }
    if alerts is None or hours <= 0:
        return unavailable

    selected: list[tuple[AlertSnapshot, datetime, datetime]] = []
    try:
        window_start = algiers_time(as_of)
        window_end = window_start + timedelta(hours=hours)
        for alert in alerts:
            if alert["status"] != "nouvelle" or not _in_scope(alert, authorized_bank_id):
                continue
            start, end = algiers_time(alert["start"]), algiers_time(alert["end"])
            if start <= window_end and end >= window_start:
                selected.append((alert, start, end))
    except (ValueError, OverflowError):
        return unavailable

    selection = scope_label(authorized_bank_id)
    window = period_label(window_start, window_end)
    if not selected:
        return {
            "status": "no_alerts",
            "answer": f"Aucune nouvelle alerte pour {selection} {window} (heure d’Alger).",
            "sources": [],
        }

    selected.sort(key=lambda entry: (PRIORITY_ORDER.get(entry[0]["priority"], 3), entry[1], entry[0]["alert_id"]))
    answer = [f"Brief de relève pour {selection} {window} (heure d’Alger)."]
    sources: list[AlertSource | EventSource | ForecastSource] = []
    for alert, start, end in selected[:limit]:
        answer.append(f"- {_alert_description(alert, start, end)}")
        sources.append(_alert_source(alert))
    if limit is not None and len(selected) > limit:
        remaining = len(selected) - limit
        answer.append(f"{remaining} autre(s) alerte(s) dans ce créneau. Consultez la page Alertes.")
    return {"status": "ok", "answer": "\n".join(answer), "sources": sources}
