"""Explain saved forecasts by horizon or by exact hour."""

from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from typing import Any, Literal

from .attribution import PointAttribution, point_drivers
from .events import VisibleEvent, event_source, events_at
from .forecasts import ForecastPoint, ForecastSnapshot, ForecastSource, saved_forecast_points
from .formatting import algiers_time, number_label, scope_label, signed_label, time_label
from .quality import BENCHMARKED_HOURS, evaluation_context, evaluation_description

Audience = Literal["operations", "bank_admin", "bank_user", "manager"]
_IN_FORECAST = {"confirme", "estime", "approuve"}
_STATUS_LABELS = {"confirme": "confirmé", "estime": "estimé", "approuve": "approuvé"}


def _event_notes(
    forecast: ForecastSnapshot, scoped_events: Sequence[VisibleEvent], hour: datetime
) -> tuple[list[dict], list[str]]:
    events = {event["event_id"]: event for event in scoped_events if event["status"] in _IN_FORECAST}
    effects = []
    notes = []
    for effect in forecast.get("explanations", []):
        event = events.get(effect["event_id"])
        if event is None or effect["status"] not in _IN_FORECAST:
            continue
        bank = effect.get("bank_id", forecast["bank_id"])
        if forecast["bank_id"] != "ALL" and bank != forecast["bank_id"]:
            continue
        if event["bank_id"] is not None and event["bank_id"] != bank:
            continue
        start, end = effect.get("start", event["start"]), effect.get("end", event["end"])
        try:
            in_window = algiers_time(start) <= hour <= algiers_time(end)
        except ValueError:
            continue
        if in_window:
            effects.append({
                "event_id": event["event_id"],
                "title": event["title"],
                "status": _STATUS_LABELS[effect["status"]],
                "bank_id": bank,
                "start": start,
                "end": end,
                "effect_pct": effect["effect_pct"],
                "effect_lo_pct": effect.get("effect_lo_pct"),
                "effect_hi_pct": effect.get("effect_hi_pct"),
            })

    for event in scoped_events:
        if event["status"] == "estime" and event["source"] == "calendar":
            text = f"La date de « {event['title']} » est estimée."
            confidence = event.get("confidence")
            if confidence is not None and 0 <= confidence <= 1:
                text += f" La confiance indiquée dans le calendrier est de {number_label(confidence * 100)} %."
            notes.append(text)
        elif event["status"] in {"propose", "en_attente"}:
            status = "proposé" if event["status"] == "propose" else "en attente de validation"
            notes.append(
                f"« {event['title']} » est {status}. "
                "Son effet potentiel relève du scénario de validation."
            )
    declarations = Counter(
        (event["bank_id"], channel)
        for event in scoped_events
        if event["source"] == "declared" and event["status"] != "rejete"
        for channel in set(event["channels"])
        if forecast["channel"] in ("ALL", channel)
    )
    if any(count > 1 for count in declarations.values()):
        notes.append("Plusieurs déclarations se chevauchent sur une même banque et un même canal à cette heure.")
    return effects, notes


def _point_explanation(
    forecast: ForecastSnapshot,
    source: ForecastSource,
    timestamp: datetime,
    point: ForecastPoint,
    *,
    audience: Audience,
    scoped_events: Sequence[VisibleEvent],
    metrics: Mapping[str, Any] | None,
    history_span_hours: int | None,
    attributions: Sequence[PointAttribution],
) -> dict:
    lead = int((timestamp - algiers_time(source["as_of"])).total_seconds() // 3600)
    yhat, normal, baseline = point["yhat"], point.get("normal"), point.get("baseline")
    lo, hi = point.get("lo"), point.get("hi")
    has_band = lo is not None and hi is not None and 0 <= lo <= yhat <= hi
    pct = round(100 * (yhat / normal - 1), 1) if normal is not None and normal > 0 else None
    effects, uncertainty = _event_notes(forecast, scoped_events, timestamp)
    active_ids = {event["event_id"] for event in scoped_events if event["status"] in _IN_FORECAST}
    drivers = point_drivers(attributions, source, timestamp, yhat, active_ids)
    quality = evaluation_context(metrics, forecast.get("model", ""), lead, source["channel"])

    text = f"+{lead} h, le {time_label(timestamp)} — {number_label(yhat)} transactions prévues sur cette heure."
    if normal is not None:
        text += f" Le volume habituel est de {number_label(normal)} transactions sur une heure."
        if pct is not None:
            text += f" L’écart au niveau habituel est de {signed_label(pct)} %."
    else:
        uncertainty.append("Le niveau habituel est indisponible pour cette heure.")
    if has_band:
        text += f" Fourchette estimée de {number_label(lo)} à {number_label(hi)} transactions sur cette heure."
        if audience == "manager":
            text += " Le volume réel peut sortir de cette zone."
    elif lo is not None and hi is not None:
        uncertainty.append("La fourchette enregistrée est incohérente avec le volume prévu.")
    else:
        uncertainty.append("La fourchette de cette heure est indisponible.")
    if audience != "manager" and baseline is not None:
        text += f" La référence saisonnière enregistrée est de {number_label(baseline)} tx/h."
    if audience == "operations" and point["is_peak"]:
        text += " Pic de volume attendu."

    for effect in effects:
        bank = f" pour {effect['bank_id']}" if source["bank_id"] == "ALL" else ""
        text += (
            f" Effet estimé de « {effect['title']} »{bank} sur les heures et canaux concernés "
            f"de {signed_label(effect['effect_pct'])} %."
        )
        effect_low, effect_high = effect["effect_lo_pct"], effect["effect_hi_pct"]
        if effect_low is not None and effect_high is not None:
            text += f" Fourchette d’effet de {signed_label(effect_low)} % à {signed_label(effect_high)} %."
        if audience == "bank_admin":
            text += f" Statut enregistré dans la prévision « {effect['status']} »."
    if (breakdown := drivers["breakdown"]) is not None:
        text += (
            f" Base de la décomposition de {number_label(breakdown['reference'])} tx/h, "
            f"effets d’événements de {signed_label(breakdown['event'])} tx/h, "
            f"facteurs saisonniers de {signed_label(breakdown['seasonal'])} tx/h "
            f"et autres facteurs de {signed_label(breakdown['other'])} tx/h."
        )
        text += " " + " ".join(driver["explanation"] for driver in drivers["top_drivers"])
    else:
        text += f" {drivers['note']}"

    thin_history = history_span_hours is not None and history_span_hours < 4 * 7 * 24
    limited = quality is None or not has_band or normal is None or thin_history
    if thin_history:
        uncertainty.append("La série dispose de moins de quatre semaines de recul saisonnier.")
    if quality is None:
        uncertainty.append("Les mesures historiques pour cette échéance et ce moteur sont indisponibles.")
    else:
        text += f" {evaluation_description(quality)}"
        if forecast.get("model", "").startswith("ml9_per_horizon_selection"):
            text += " Le modèle livré a ensuite été réentraîné."
    if limited:
        text += " Je dispose de peu d’éléments pour qualifier la fiabilité de cette estimation."
    if uncertainty:
        text += " " + " ".join(uncertainty)

    return {
        "ts": point["ts"],
        "lead_hours": lead,
        "yhat": yhat,
        "normal": normal,
        "seasonal_baseline": baseline,
        "vs_usual_pct": pct,
        "range": {"lo": lo, "hi": hi} if has_band else None,
        "event_effects": effects,
        "uncertainty_sources": uncertainty,
        "confidence": "limited" if limited else "historical_evidence",
        "evaluation": quality,
        "attribution": drivers,
        "answer": text,
    }


def explain_forecast(
    forecast: ForecastSnapshot | None,
    *,
    authorized_bank_id: str,
    channel: str,
    at: str | None = None,
    audience: Audience = "bank_user",
    visible_events: Sequence[VisibleEvent] = (),
    metrics: Mapping[str, Any] | None = None,
    history_span_hours: int | None = None,
    attributions: Sequence[PointAttribution] = (),
) -> dict:
    """Explain +1/+24/+168 h, or the exact saved forecast hour selected by the caller."""
    unavailable = {
        "status": "unavailable",
        "answer": "Aucune prévision disponible pour ce périmètre et cette échéance.",
        "hours": [],
        "sources": [],
    }
    saved = saved_forecast_points(forecast, authorized_bank_id, channel)
    if forecast is None or saved is None:
        return unavailable
    source, points = saved
    origin = algiers_time(source["as_of"])
    try:
        targets = [algiers_time(at)] if at is not None else [origin + timedelta(hours=lead) for lead in BENCHMARKED_HOURS]
    except (ValueError, OverflowError):
        return unavailable

    by_hour = dict(points)
    hours = []
    missing = []
    cited_events: dict[str, VisibleEvent] = {}
    for timestamp in targets:
        point = by_hour.get(timestamp)
        if point is None:
            missing.append(time_label(timestamp))
            continue
        scoped_events = events_at(visible_events, authorized_bank_id, channel, timestamp)
        hours.append(_point_explanation(
            forecast, source, timestamp, point, audience=audience, scoped_events=scoped_events,
            metrics=metrics, history_span_hours=history_span_hours, attributions=attributions,
        ))
        cited_events.update({event["event_id"]: event for event in scoped_events if event["status"] != "rejete"})
    if not hours:
        return unavailable
    if at is not None:
        source["ts"] = hours[0]["ts"]
    sources = [source, *(event_source(event) for event in cited_events.values())]
    if any(hour["evaluation"] is not None for hour in hours):
        sources.append({"type": "model_metrics", "id": "metrics"})

    answer = [f"Prévision pour {scope_label(authorized_bank_id, channel)} (heure d’Alger)."]
    answer.extend(hour["answer"] for hour in hours)
    if missing:
        answer.append(f"Heures sans prévision enregistrée — {', '.join(missing)}.")
    if cited_events:
        answer.append("Les effets d’événements rares reposent sur peu d’exemples historiques.")
    return {"status": "partial" if missing else "ok", "answer": "\n\n".join(answer), "hours": hours, "sources": sources}
