"""Historical evaluation context for forecast explanations."""

from collections.abc import Mapping
from math import isfinite
from typing import Any

from .formatting import number_label

BENCHMARKED_HOURS = (1, 24, 168)
_LIGHTGBM_RUNS = ("ml9_per_horizon_selection", "ml8_replay_to_2026_04_30")
_CATBOOST_RUNS = ("catboost_ensemble", "catboost_ensemble_replay_to_2026_09_30")


def _benchmark_engine(model: str, lead: int) -> str | None:
    if model in ("seasonal_baseline_with_uplift", "baseline_seasonal_naive"):
        return "baseline"
    if model in _CATBOOST_RUNS:
        return "model"
    for name in _LIGHTGBM_RUNS:
        if model == name or (model.startswith(f"{name}_h") and f"h{lead}" in model[len(name) + 1:].split("_")):
            return "model"
    return None


def evaluation_context(
    metrics: Mapping[str, Any] | None, model: str, lead: int, channel: str
) -> dict | None:
    engine = _benchmark_engine(model, lead)
    if metrics is None or engine is None or lead not in BENCHMARKED_HOURS:
        return None
    horizon = f"{lead}h"
    global_row = next((row for row in metrics.get("horizons", []) if row.get("horizon") == horizon), None)
    if global_row is None:
        return None
    channel_row = next(
        (row for row in metrics.get("by_channel", []) if row.get("horizon") == horizon and row.get("channel") == channel),
        None,
    )
    score = (channel_row or global_row).get(engine, {})
    n, wape = score.get("n"), score.get("wape")
    if not isinstance(n, int) or n < 2 or not isinstance(wape, (int, float)) or not isfinite(wape) or wape < 0:
        return None

    coverage = (global_row.get("coverage_80") if model in _CATBOOST_RUNS
                else global_row.get("coverage_by_engine", {}).get(engine))
    result = {
        "horizon_hours": lead,
        "observations": n,
        "wape_pct": round(wape * 100, 1),
        "scope": "canal, toutes banques confondues" if channel_row else "ensemble des séries banque et canal",
        "coverage_pct": None,
        "model_feature_importance": [],
    }
    if isinstance(coverage, (int, float)) and 0 <= coverage <= 1:
        result["coverage_pct"] = round(coverage * 100, 1)

    if engine == "model":
        features = [
            row for row in metrics.get("feature_importance", [])
            if row.get("horizon") == horizon and isinstance(row.get("gain"), (int, float)) and 0 <= row["gain"] <= 1
        ]
        features.sort(key=lambda row: -row["gain"])
        result["model_feature_importance"] = [
            {"feature": row["feature"], "gain_pct": round(row["gain"] * 100, 1)} for row in features[:3]
        ]
    return result


def evaluation_description(evaluation: dict) -> str:
    wape = number_label(evaluation["wape_pct"])
    n = number_label(evaluation["observations"])
    text = (
        f"Lors de l’évaluation historique à +{evaluation['horizon_hours']} h, "
        f"l’erreur absolue totale représentait {wape} % du volume observé sur {n} points "
        f"({evaluation['scope']})."
    )
    coverage = evaluation["coverage_pct"]
    if coverage is not None:
        text += f" La fourchette couvrait {number_label(coverage)} % des points testés par banque et canal."
    return text
