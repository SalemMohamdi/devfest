"""Summarize additive evidence for the exact forecast hour it describes."""

from collections.abc import Collection, Sequence
from datetime import datetime
from math import fsum, isclose, isfinite
from typing import Literal, NotRequired, TypedDict

from .forecasts import ForecastSource
from .formatting import algiers_time, signed_label


class Contribution(TypedDict):
    label: str
    group: Literal["event", "seasonal", "other"]
    tx_per_hour: float
    event_id: NotRequired[str]


class PointAttribution(TypedDict):
    run_id: str
    bank_id: str
    channel: str
    ts: str
    reference_tx_per_hour: float
    contributions: list[Contribution]


class Driver(Contribution):
    share_of_forecast_pct: float | None
    explanation: str


class DriverReport(TypedDict):
    status: Literal["ok", "conflict", "unavailable"]
    note: str
    top_drivers: list[Driver]
    drivers: list[Driver]
    breakdown: dict[str, float] | None


def point_drivers(
    records: Sequence[PointAttribution],
    source: ForecastSource,
    hour: datetime,
    yhat: float,
    visible_event_ids: Collection[str],
) -> DriverReport:
    unavailable: DriverReport = {
        "status": "unavailable",
        "note": "Contributions détaillées indisponibles pour cette heure.",
        "top_drivers": [],
        "drivers": [],
        "breakdown": None,
    }
    matching = []
    for record in records:
        if (record["run_id"], record["bank_id"], record["channel"]) != (source["id"], source["bank_id"], source["channel"]):
            continue
        try:
            if algiers_time(record["ts"]) == hour:
                matching.append(record)
        except ValueError:
            continue
    if not matching:
        return unavailable

    record = matching[0]
    contributions = record["contributions"]
    reference = record["reference_tx_per_hour"]
    if any(factor.get("event_id") and factor["event_id"] not in visible_event_ids for factor in contributions):
        return unavailable
    volumes = [reference, *(factor["tx_per_hour"] for factor in contributions)]
    # Saved forecast volumes are rounded to a tenth of a transaction per hour.
    if (
        any(other != record for other in matching[1:])
        or not all(isfinite(value) for value in volumes)
        or reference < 0
        or not isclose(fsum(volumes), yhat, abs_tol=0.050000001, rel_tol=0)
    ):
        unavailable["status"] = "conflict"
        unavailable["note"] = "Les contributions disponibles ne concordent pas avec la prévision enregistrée."
        return unavailable

    breakdown = {"reference": reference, "event": 0.0, "seasonal": 0.0, "other": 0.0}
    drivers: list[Driver] = []
    for factor in sorted(contributions, key=lambda item: -abs(item["tx_per_hour"])):
        volume = factor["tx_per_hour"]
        breakdown[factor["group"]] += volume
        label = factor["label"]
        if factor["group"] == "event" and not factor.get("event_id"):
            label = "Effets d’événements"
        share = round(100 * volume / yhat, 1) if yhat else None
        explanation = f"{label} représente {signed_label(volume)} tx/h"
        if factor["group"] == "event":
            explanation = f"Contribution estimée de « {label} » de {signed_label(volume)} tx/h"
        if share is not None:
            explanation += f" ({signed_label(share)} % du volume prévu)"
        drivers.append({
            **factor,
            "label": label,
            "share_of_forecast_pct": share,
            "explanation": f"{explanation}.",
        })
    return {
        "status": "ok",
        "note": "Les parts signées sont rapportées au volume prévu pour cette heure.",
        "top_drivers": drivers[:3],
        "drivers": drivers,
        "breakdown": {key: round(value, 3) for key, value in breakdown.items()},
    }
