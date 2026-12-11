"""BE-9 — GET /api/model/metrics: the content of ml/artifacts/metrics.json, written by M1 (ml/evaluate.py, ML-4).
Until that file exists the route answers 404 with a clear message, so the Model page can say "not available yet".
"""
import json

from fastapi import APIRouter, Depends, HTTPException, status

from backend.app.config import ROOT
from backend.app.models import User
from backend.app.security import get_current_user

router = APIRouter(prefix="/model", tags=["model"])

METRICS_FILE = ROOT / "ml" / "artifacts" / "metrics.json"


@router.get("/metrics")
def metrics(_user: User = Depends(get_current_user)) -> dict:
    """{split, horizons:[{horizon, baseline, model, selected, coverage_80, peak_recall, false_alarm_rate}], ...}"""
    if not METRICS_FILE.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND,
                            detail="metrics.json not available yet (written by ml/evaluate.py, ML-4)")
    try:
        return json.loads(METRICS_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, detail="metrics.json is not valid JSON") from None
