"""Publish the October CatBoost benchmark and serving model feature importances."""
from csv import DictReader
from functools import cache
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status

from backend.app.config import ROOT
from backend.app.models import User
from backend.app.security import get_current_user
from ml.config import HORIZONS
from ml.stage6 import FINAL_MODELS, MODEL_VERSION, Stage6Unavailable, load_catboost

router = APIRouter(prefix="/model", tags=["model"])

METRICS_FILE = ROOT / "models" / "tuning" / "best" / "forecast_metrics.csv"
CHANNEL_METRICS_FILE = ROOT / "models" / "cv" / "october_wape_by_channel.csv"


@cache
def _read_metrics(path: Path, channel_path: Path) -> dict:
    with path.open(encoding="utf-8", newline="") as file:
        rows = {(row["horizon"], row["model"]): row for row in DictReader(file) if row["fold"] == "F4 Oct"}
    with channel_path.open(encoding="utf-8", newline="") as file:
        by_channel = [{
            "horizon": f"{row['horizon_hours']}h",
            "channel": row["channel"],
            "n_forecasts": int(row["n"]),
            "baseline_wape": float(row["baseline_wape"]) if row["baseline_wape"] else None,
            "model_wape": float(row["model_wape"]) if row["model_wape"] else None,
        } for row in DictReader(file)]
    horizons, features = [], []
    for h in HORIZONS:
        baseline = rows[str(h), "Seasonal naive"]
        catboost = rows[str(h), "CatBoost"]
        keys = ("wape", "mae", "mase", "wql")
        label = f"{h}h"
        horizons.append({
            "horizon": label, "n_forecasts": int(catboost["n"]), "selected": "catboost",
            "baseline": {key: float(baseline[key]) for key in keys},
            "model": {key: float(catboost[key]) for key in keys},
            "coverage_80": float(catboost["picp"]),
        })
        model = load_catboost(FINAL_MODELS, h)
        importance = model.get_feature_importance(type="PredictionValuesChange", thread_count=2)
        features.extend({"horizon": label, "feature": name, "gain": float(score) / 100}
                        for name, score in zip(model.feature_names_, importance))
    return {
        "model_version": MODEL_VERSION,
        "split": {"train": ["2025-01-01", "2026-09-30"], "val": ["2026-02-04", "2026-02-21"],
                  "test": ["2026-10-01", "2026-10-30"]},
        "horizons": horizons, "by_channel": by_channel, "feature_importance": features,
    }


@router.get("/metrics")
def metrics(_user: User = Depends(get_current_user)) -> dict:
    """Read measured CatBoost and seasonal-naive results from the October holdout."""
    if not METRICS_FILE.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND,
                            detail="The saved CatBoost benchmark is unavailable.")
    try:
        return _read_metrics(METRICS_FILE, CHANNEL_METRICS_FILE)
    except Stage6Unavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail="CatBoost artifacts are unavailable.") from exc
    except (KeyError, OSError, ValueError, TypeError) as exc:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, detail="The CatBoost benchmark is incomplete.") from exc
