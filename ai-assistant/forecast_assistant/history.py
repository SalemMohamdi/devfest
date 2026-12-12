"""Compare saved forecasts with authorized historical observations and labels."""

import re
import unicodedata
from collections.abc import Sequence
from statistics import fmean
from typing import TypedDict

from .events import VisibleEvent, event_matches_selection, event_source, events_at
from .forecasts import ForecastSnapshot, saved_forecast_points
from .formatting import algiers_time, number_label, period_label, scope_label, signed_label, time_label


class HistoryPoint(TypedDict):
    ts: str
    value: float | None


class HistorySnapshot(TypedDict):
    bank_id: str
    channel: str
    freq: str
    points: list[HistoryPoint]


class HistoricalLabel(TypedDict):
    label_id: str
    bank_id: str | None
    channel: str
    start_datetime: str
    end_datetime: str
    label_type: str


def _category_key(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def _recurrence_key(event: VisibleEvent) -> tuple[str, str, str]:
    # Recurring calendar entries can carry both the Gregorian and Hijri year in their titles.
    title = re.sub(r"\b\d{4}(?:\s+h\b)?\b", "", _category_key(event["title"]))
    return event["source"], _category_key(event.get("category", "")), " ".join(re.findall(r"\w+", title))


def compare_past_event(
    forecast: ForecastSnapshot | None,
    history: HistorySnapshot | None,
    *,
    authorized_bank_id: str,
    channel: str,
    event_id: str,
    visible_events: Sequence[VisibleEvent],
) -> dict:
    """Compare the same relative hours of a recurring event against a prior observed occurrence."""
    unavailable = {
        "status": "unavailable",
        "answer": "Aucune période passée comparable avec des observations appariées pour ce périmètre.",
        "sources": [],
    }
    saved = saved_forecast_points(forecast, authorized_bank_id, channel)
    if (
        saved is None or history is None or history["freq"] != "hour"
        or history["bank_id"] != authorized_bank_id or history["channel"] != channel
    ):
        return unavailable
    scoped = [event for event in visible_events if event_matches_selection(event, authorized_bank_id, channel)]
    target = next((event for event in scoped if event["event_id"] == event_id and event["status"] != "rejete"), None)
    if target is None:
        return unavailable
    source, points = saved
    origin = algiers_time(source["as_of"])
    try:
        start, end = algiers_time(target["start"]), algiers_time(target["end"])
        observations = {algiers_time(point["ts"]): point["value"] for point in history["points"]}
    except ValueError:
        return unavailable
    requested = [(hour - start, point["yhat"]) for hour, point in points if start <= hour <= end]
    if not requested:
        return unavailable

    recurrence = _recurrence_key(target)
    if not recurrence[2]:
        return unavailable
    candidates = []
    for event in scoped:
        if (
            event["status"] not in {"confirme", "approuve"} or event["bank_id"] != target["bank_id"]
            or _recurrence_key(event) != recurrence
        ):
            continue
        try:
            prior_start, prior_end = algiers_time(event["start"]), algiers_time(event["end"])
        except ValueError:
            continue
        if prior_start <= prior_end <= origin and prior_end < start:
            candidates.append((prior_start, prior_end, event))
    candidates.sort(key=lambda entry: (entry[0], entry[2]["event_id"]), reverse=True)

    for prior_start, prior_end, event in candidates:
        paired = []
        for offset, prediction in requested:
            hour = prior_start + offset
            value = observations.get(hour)
            if hour <= prior_end and value is not None:
                paired.append((hour, prediction, value))
        if not paired:
            continue
        predicted = round(fmean(item[1] for item in paired), 1)
        observed = round(fmean(item[2] for item in paired), 1)
        label = scope_label(authorized_bank_id, channel)
        return {
            "status": "ok",
            "answer": (
                f"Comparaison pour {label} avec « {event['title']} » {period_label(prior_start, prior_end)} "
                f"(heure d’Alger). Sur {len(paired)} des {len(requested)} heures prévues, "
                f"la moyenne est de {number_label(predicted)} tx/h dans la prévision et de "
                f"{number_label(observed)} tx/h dans l’historique, au même stade de l’événement."
            ),
            "comparison": {
                "forecast_event_id": event_id,
                "past_event_id": event["event_id"],
                "matched_hours": len(paired),
                "forecast_hours_in_period": len(requested),
                "forecast_mean_tx_per_hour": predicted,
                "observed_mean_tx_per_hour": observed,
            },
            "sources": [
                source, event_source(target), event_source(event),
                {
                    "type": "history",
                    "id": f"{authorized_bank_id}/{channel}/{event['event_id']}",
                    "bank_id": authorized_bank_id, "channel": channel,
                    "start": paired[0][0].isoformat(), "end": paired[-1][0].isoformat(),
                },
            ],
        }
    return unavailable


def explain_deviation(
    forecast: ForecastSnapshot | None,
    *,
    authorized_bank_id: str,
    channel: str,
    at: str,
    visible_events: Sequence[VisibleEvent] = (),
    labels: Sequence[HistoricalLabel] = (),
) -> dict:
    """Describe a replay deviation and cite overlapping hypotheses."""
    unavailable = {
        "status": "unavailable",
        "answer": "Une prévision et une observation sont nécessaires pour examiner l’écart à cette heure.",
        "hypotheses": [],
        "sources": [],
    }
    saved = saved_forecast_points(forecast, authorized_bank_id, channel)
    if saved is None:
        return unavailable
    try:
        hour = algiers_time(at)
    except ValueError:
        return unavailable
    source, points = saved
    point = dict(points).get(hour)
    if point is None or (observed := point.get("observed")) is None:
        return unavailable

    source["ts"] = point["ts"]
    yhat = point["yhat"]
    difference = round(observed - yhat, 1)
    pct = round(100 * (observed / yhat - 1), 1) if yhat > 0 else None
    lo, hi = point.get("lo"), point.get("hi")
    outside = (observed < lo or observed > hi) if lo is not None and hi is not None and lo <= yhat <= hi else None
    answer = (
        f"{scope_label(authorized_bank_id, channel)}, le {time_label(hour)} (heure d’Alger). "
        f"Volume observé de {number_label(observed)} tx/h pour {number_label(yhat)} tx/h prévus. "
        f"Écart de {signed_label(difference)} tx/h"
    )
    answer += f" ({signed_label(pct)} %)." if pct is not None else "."
    if outside is True:
        answer += " Le volume observé sort de la fourchette prévue."
    elif outside is False:
        answer += " Le volume observé reste dans la fourchette prévue."

    hypotheses = []
    sources = [source]
    if difference:
        for event in events_at(visible_events, authorized_bank_id, channel, hour):
            if event["status"] == "rejete":
                reason = f"Vérifier si la déclaration rejetée « {event['title']} » a quand même eu lieu."
                kind = "rejected_event"
            elif _category_key(event.get("category", "")).startswith("maintenance"):
                reason = f"Vérifier les horaires réellement exécutés de la maintenance « {event['title']} »."
                kind = "maintenance"
            else:
                continue
            evidence = event_source(event)
            hypotheses.append({"kind": kind, "text": reason, "source": evidence})
            sources.append(evidence)

        for label in labels:
            if label["bank_id"] not in (None, "", authorized_bank_id) and authorized_bank_id != "ALL":
                continue
            if channel != "ALL" and label["channel"] not in ("", "ALL", channel):
                continue
            try:
                if not algiers_time(label["start_datetime"]) <= hour <= algiers_time(label["end_datetime"]):
                    continue
            except ValueError:
                continue
            kind = _category_key(label["label_type"])
            if kind == "maintenance":
                reason = "Une fenêtre de maintenance a été annotée à cette heure. Vérifier son effet sur le canal."
            elif kind == "pic_inexplique" and difference > 0:
                reason = "Un pic inhabituel a été annoté à cette heure. Sa cause reste à examiner."
            elif kind == "incident_baisse" and difference < 0:
                reason = "Une baisse inhabituelle a été annotée à cette heure. Vérifier les conditions observées."
            else:
                continue
            evidence = {"type": "label", "id": label["label_id"]}
            hypotheses.append({"kind": kind, "text": reason, "source": evidence})
            sources.append(evidence)
        if hypotheses:
            answer += " Hypothèses à vérifier.\n" + "\n".join(f"- {item['text']}" for item in hypotheses)
        else:
            answer += " Aucune hypothèse documentée pour cette heure dans les événements et labels disponibles."

    return {
        "status": "ok" if difference else "no_deviation",
        "answer": answer,
        "deviation": {"observed": observed, "yhat": yhat, "delta_tx_per_hour": difference, "delta_pct": pct,
                      "outside_range": outside},
        "hypotheses": hypotheses,
        "sources": sources,
    }
