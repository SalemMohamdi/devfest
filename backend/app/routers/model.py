"""BE-9 — GET /api/model/metrics: the quality figures of the model selected by FORECAST_MODEL.
- lightgbm / baseline -> ml/artifacts/metrics.json, written by M1 (ml/evaluate.py, ML-4);
- catboost -> ml_catboost/artifacts/metrics.json (the team's October report for the CatBoost ensemble).
Until the file exists the route answers 404 with a clear message, so the Model page can say "not available yet".
"""
import json

from fastapi import APIRouter, Depends, HTTPException, status

from backend.app.config import ROOT, settings
from backend.app.models import User
from backend.app.security import get_current_user

router = APIRouter(prefix="/model", tags=["model"])

METRICS_FILE = ROOT / "ml" / "artifacts" / "metrics.json"
CATBOOST_METRICS_FILE = ROOT / "ml_catboost" / "artifacts" / "metrics.json"


@router.get("/metrics")
def metrics(_user: User = Depends(get_current_user)) -> dict:
    """{split, horizons:[{horizon, baseline, model, selected, coverage_80, peak_recall, false_alarm_rate}], ...}"""
    path = CATBOOST_METRICS_FILE if settings.forecast_model == "catboost" else METRICS_FILE
    if not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND,
                            detail="metrics.json not available yet (written by ml/evaluate.py, ML-4)")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, detail="metrics.json is not valid JSON") from None
