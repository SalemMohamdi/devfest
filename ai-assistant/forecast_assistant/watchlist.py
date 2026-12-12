"""Identify forecast hours whose upper bound reaches the configured volume threshold."""

from collections.abc import Sequence
from datetime import datetime
from typing import Literal, NotRequired, TypedDict

from .forecasts import ForecastPoint, ForecastSnapshot, ForecastSource, saved_forecast_points
from .formatting import algiers_time, number_label, scope_label, time_label


class VolumeRule(TypedDict):
    pct_increase: float
    min_volume: float
    abs_threshold: NotRequired[float | None]


class WatchHour(TypedDict):
    ts: str
    yhat: float
    lo: float
    hi: float
    threshold: float


class WatchlistAnswer(TypedDict):
    status: Literal["ok", "no_watch", "unavailable"]
    answer: str
    hours: list[WatchHour]
    sources: list[ForecastSource]


def _volume_threshold(point: ForecastPoint, rule: VolumeRule, margin: float) -> float | None:
    normal, absolute = point.get("normal"), rule.get("abs_threshold")
    if normal is None:
        return absolute
    # The app triggers on the relative rule (including its floor) OR the absolute threshold.
    relative = max(normal * (1 + rule["pct_increase"] / 100) * margin, rule["min_volume"])
    return relative if absolute is None else min(relative, absolute)


def forecast_watchlist(
    forecast: ForecastSnapshot | None,
    rule: VolumeRule | None,
    *,
    authorized_bank_id: str,
    channel: str,
    margins: Sequence[float] = (),
) -> WatchlistAnswer:
    """Read one bank/channel forecast and its already resolved volume rule."""
    unavailable: WatchlistAnswer = {
        "status": "unavailable",
        "answer": "Prévision, seuil ou fourchette indisponible pour ce périmètre.",
        "hours": [],
        "sources": [],
    }
    if "ALL" in (authorized_bank_id, channel):
        unavailable["answer"] = "Sélectionnez une banque et un canal pour consulter les heures à surveiller."
        return unavailable
    saved = saved_forecast_points(forecast, authorized_bank_id, channel)
    if saved is None or rule is None:
        return unavailable

    source, upcoming = saved
    origin = algiers_time(source["as_of"])
    matches: list[tuple[datetime, WatchHour]] = []
    evaluated = False
    for timestamp, point in upcoming:
        yhat, lo, hi = point["yhat"], point.get("lo"), point.get("hi")
        lead = int((timestamp - origin).total_seconds() // 3600)
        margin = margins[lead - 1] if 1 <= lead <= len(margins) else 1.0
        threshold = _volume_threshold(point, rule, margin)
        if lo is None or hi is None or threshold is None or not lo <= yhat <= hi:
            continue
        evaluated = True
        if not point["is_peak"] and yhat < threshold <= hi:
            matches.append((timestamp, {
                "ts": point["ts"], "yhat": yhat, "lo": lo, "hi": hi, "threshold": threshold,
            }))

    if not evaluated:
        return unavailable
    label = scope_label(authorized_bank_id, channel)
    if not matches:
        return {
            "status": "no_watch",
            "answer": f"Aucune heure à surveiller pour {label} parmi les fourchettes évaluées.",
            "hours": [],
            "sources": [source],
        }

    first_hour, first = matches[0]
    hours = [hour for _, hour in matches]
    noun = "heure à surveiller" if len(hours) == 1 else "heures à surveiller"
    answer = (
        f"{len(hours)} {noun} pour {label}. Premier créneau le {time_label(first_hour)} (heure d’Alger). "
        f"Le volume estimé à {number_label(first['yhat'])} tx/h reste sous le seuil de "
        f"{number_label(first['threshold'])} tx/h et la borne haute atteint {number_label(first['hi'])} tx/h."
    )
    source["ts"] = first["ts"]
    return {"status": "ok", "answer": answer, "hours": hours, "sources": [source]}
