"""Answer from the peak flags and volumes in one saved, authorized forecast."""

from .forecasts import ForecastAnswer as PeakAnswer
from .forecasts import ForecastPoint as ForecastPoint
from .forecasts import ForecastSnapshot, saved_forecast_points, volume_description
from .forecasts import ForecastSource as ForecastSource
from .formatting import scope_label, time_label


def answer_next_peak(
    forecast: ForecastSnapshot | None, *, authorized_bank_id: str, channel: str
) -> PeakAnswer:
    """Describe the first future peak for the scope resolved by the caller."""
    saved = saved_forecast_points(forecast, authorized_bank_id, channel)
    if saved is None:
        return {
            "status": "unavailable",
            "answer": "Aucune prévision disponible pour ce périmètre.",
            "sources": [],
        }

    source, upcoming = saved
    selection = scope_label(authorized_bank_id, channel)
    for timestamp, point in upcoming:
        if point["is_peak"]:
            source["ts"] = point["ts"]
            answer = (
                f"Le prochain pic prévu pour {selection} est le {time_label(timestamp)} "
                f"(heure d’Alger). {volume_description(point)}"
            )
            return {"status": "ok", "answer": answer, "sources": [source]}

    end = time_label(upcoming[-1][0])
    return {
        "status": "no_peak",
        "answer": f"Aucun pic de volume attendu pour {selection} parmi les heures prévues jusqu’au {end} (heure d’Alger).",
        "sources": [source],
    }
