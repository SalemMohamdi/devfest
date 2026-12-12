"""Read the main curve of a saved forecast for an authorized selection."""

from datetime import datetime
from operator import itemgetter
from typing import Literal, NotRequired, TypedDict

from .formatting import algiers_time, number_label, scope_label, time_label


class ForecastPoint(TypedDict):
    ts: str
    yhat: float
    is_peak: bool
    lo: NotRequired[float | None]
    hi: NotRequired[float | None]
    normal: NotRequired[float | None]
    baseline: NotRequired[float | None]
    observed: NotRequired[float | None]


class ForecastEffect(TypedDict):
    event_id: str
    bank_id: NotRequired[str]
    status: str
    effect_pct: float
    effect_lo_pct: NotRequired[float | None]
    effect_hi_pct: NotRequired[float | None]
    start: NotRequired[str]
    end: NotRequired[str]


class ForecastSnapshot(TypedDict):
    run_id: str | None
    bank_id: str
    channel: str
    as_of: str
    points: list[ForecastPoint]
    explanations: NotRequired[list[ForecastEffect]]
    model: NotRequired[str]
    calculated: NotRequired[bool]


class ForecastSource(TypedDict):
    type: Literal["forecast"]
    id: str
    bank_id: str
    channel: str
    as_of: str
    ts: NotRequired[str]
    calculated: NotRequired[bool]


class ForecastAnswer(TypedDict):
    status: Literal["ok", "no_peak", "unavailable"]
    answer: str
    sources: list[ForecastSource]


def forecast_source(forecast: ForecastSnapshot) -> ForecastSource | None:
    run_id = forecast["run_id"]
    if not run_id and not forecast.get("calculated"):
        return None
    source: ForecastSource = {
        "type": "forecast",
        "id": run_id or forecast["as_of"],
        "bank_id": forecast["bank_id"],
        "channel": forecast["channel"],
        "as_of": forecast["as_of"],
    }
    if forecast.get("calculated"):
        source["calculated"] = True
    return source


def saved_forecast_points(
    forecast: ForecastSnapshot | None, bank_id: str, channel: str
) -> tuple[ForecastSource, list[tuple[datetime, ForecastPoint]]] | None:
    if forecast is None or forecast["bank_id"] != bank_id or forecast["channel"] != channel:
        return None
    source = forecast_source(forecast)
    if source is None:
        return None

    upcoming = []
    try:
        as_of = algiers_time(forecast["as_of"])
        for point in forecast["points"]:
            timestamp = algiers_time(point["ts"])
            if timestamp > as_of:
                upcoming.append((timestamp, point))
    except ValueError:
        return None
    if not upcoming:
        return None
    upcoming.sort(key=itemgetter(0))
    return source, upcoming


def volume_description(point: ForecastPoint) -> str:
    answer = f"Volume estimé à {number_label(point['yhat'])} tx/h."
    lo, hi = point.get("lo"), point.get("hi")
    if lo is not None and hi is not None:
        answer += f" Fourchette estimée de {number_label(lo)} à {number_label(hi)} tx/h."
    return answer


def explain_forecast_hour(
    forecast: ForecastSnapshot | None, *, authorized_bank_id: str, channel: str, at: str
) -> ForecastAnswer:
    """Describe the saved estimate, its range, and the usual level at an exact hour."""
    unavailable: ForecastAnswer = {
        "status": "unavailable",
        "answer": "Aucune prévision disponible pour cette heure et ce périmètre.",
        "sources": [],
    }
    saved = saved_forecast_points(forecast, authorized_bank_id, channel)
    if saved is None:
        return unavailable
    try:
        hour = algiers_time(at)
    except ValueError:
        return unavailable
    source, upcoming = saved
    point = next((point for timestamp, point in upcoming if timestamp == hour), None)
    if point is None:
        return unavailable

    label = scope_label(authorized_bank_id, channel)
    answer = f"Prévision pour {label} le {time_label(hour)} (heure d’Alger). {volume_description(point)}"
    normal = point.get("normal")
    if normal is not None:
        answer += f" Niveau habituel de {number_label(normal)} tx/h."
    source["ts"] = point["ts"]
    return {"status": "ok", "answer": answer, "sources": [source]}
