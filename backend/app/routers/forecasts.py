"""BE-5 — /api/forecasts, /api/forecasts/summary, POST /api/forecasts/run (ARCHITECTURE.md §7.2).
Isolation goes through scope.resolve_bank_ids (403 outside scope). Every run is audited.
"""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.db import get_db
from backend.app.models import Bank, EventCategory, ForecastRun, User
from backend.app.routers.alerts import alert_out
from backend.app.schemas import ForecastOut, RunIn, RunOut, SummaryCard, SummaryOut, WindowAdviceOut
from backend.app.scope import resolve_bank_ids
from backend.app.security import get_current_user
from backend.app.services import advisor
from backend.app.services import forecasting as fc
from backend.app.codes import CHANNELS as CHANNEL_CODES
from backend.app.timeutil import parse_iso, to_iso

router = APIRouter(prefix="/forecasts", tags=["forecasts"])

Channel = Literal["ALL", "TPE", "GAB", "ECOMMERCE", "MOBILE", "GUICHET"]
CARD_LEADS = {"1h": 1, "24h": 24, "168h": 168}


def _as_of(value: str | None):
    try:
        return fc.check_as_of(value)
    except ValueError:
        raise HTTPException(422, detail="as_of must be ISO 8601") from None


@router.post("/run", response_model=RunOut)
def run(body: RunIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> RunOut:
    """New forecast run for the user's scope (central admin without bank_id = all 5 banks).
    Generates the "Pic de volume attendu" alerts and supersedes the previous open ones."""
    _, bank_ids = resolve_bank_ids(user, body.bank_id)
    r = fc.create_run(db, user, bank_ids, _as_of(body.as_of))
    new_alerts = [alert_out(a) for a in r.alerts_created]
    return RunOut(run_id=r.run_id, as_of=r.as_of, created_at=r.created_at,
                  alerts_created=len(new_alerts), alerts=new_alerts)


@router.get("", response_model=ForecastOut)
def get_forecast(
    bank_id: str | None = Query(None, description="BNK_01..05, or ALL (central admin). Default: own bank / ALL"),
    channel: Channel = "ALL",
    horizon: int = Query(168, ge=1, le=168, description="hours ahead"),
    as_of: str | None = Query(None, description="Default: AS_OF demo clock. Earlier = replay (observed filled)"),
    scenario: bool = Query(False, description="Add the 'if approved' curve (scenario_yhat): own pending events + proposed calendar events"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ForecastOut:
    label, bank_ids = resolve_bank_ids(user, bank_id)
    origin = _as_of(as_of)
    runs = fc.ensure_runs(db, user, bank_ids, origin)
    newest = db.get(ForecastRun, max(runs.values())) if runs else None
    capacity = db.scalar(select(func.sum(Bank.capacity_tx_per_hour)).where(Bank.bank_id.in_(bank_ids)))
    return ForecastOut(
        run_id=newest.run_id if newest else None,
        as_of=to_iso(origin),
        model=newest.model_version if newest else fc.BASELINE_MODEL,
        bank_id=label,
        channel=channel,
        points=fc.read_points(db, runs, channel, horizon, label, origin, scenario=scenario),
        # forecast with vs without each event, per bank (ml.predict.explain), stored with the run.
        # Pending / proposed events only appear when the scenario is asked for.
        explanations=[x for x in fc.read_explanations(db, runs)
                      if scenario or x["status"] not in ("en_attente", "propose")],
        capacity_tx_per_hour=capacity,
    )


@router.get("/windows", response_model=WindowAdviceOut)
def windows(
    category: str = Query(..., description="declared-event category code, e.g. maintenance_ou_incident_planifie"),
    channels: str = Query(..., description="comma-separated channels concerned, e.g. GAB,TPE"),
    duration_hours: int = Query(..., ge=1, le=168),
    start: str | None = Query(None, description="slot chosen in the form (+01:00): compared with the suggestions"),
    bank_id: str | None = Query(None, description="bank roles: their own bank (default). Central admin: required"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> WindowAdviceOut:
    """Smart Window Advisor: the 3 lowest-risk slots in the bank's +168 h forecast for a movable event
    (maintenance, campaign). Read-only decision support: nothing is created, the user picks and submits."""
    label, bank_ids = resolve_bank_ids(user, bank_id)
    if label == "ALL":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="choose one bank (bank_id)")
    cat = db.get(EventCategory, category)
    if cat is None or cat.source != "declared":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="category must be a declared-event category")
    chosen = [c.strip() for c in channels.split(",") if c.strip()]
    if not chosen or any(c not in CHANNEL_CODES for c in chosen):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="channels must be among " + ",".join(CHANNEL_CODES))
    try:
        requested = parse_iso(start) if start else None
    except ValueError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="start must be ISO 8601") from None
    origin = fc.check_as_of(None)  # always the live forecast: you plan the future, not a replay
    runs = fc.ensure_runs(db, user, [label], origin)
    run = db.get(ForecastRun, runs[label])
    result = advisor.advise(db, label, run.run_id, category=category, channels=chosen, duration_hours=duration_hours,
                            requested_start=requested)
    return WindowAdviceOut(run_id=run.run_id, model=run.model_version, bank_id=label, category=category,
                           channels=chosen, duration_hours=duration_hours, **result)


@router.get("/summary", response_model=SummaryOut)
def summary(
    bank_id: str | None = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> SummaryOut:
    """The 3 dashboard cards (+1h, +24h, +7j) for the bank total, with the next expected peak in each window."""
    label, bank_ids = resolve_bank_ids(user, bank_id)
    origin = fc.check_as_of(None)
    runs = fc.ensure_runs(db, user, bank_ids, origin)
    points = fc.read_points(db, runs, "ALL", 168, label, origin)
    by_lead = {p["lead"]: p for p in points}

    cards = []
    for name, lead in CARD_LEADS.items():
        p = by_lead.get(lead)
        peak = next((q for q in points if q["lead"] <= lead and q["is_peak"]), None)
        pct = round((p["yhat"] / p["normal"] - 1) * 100, 1) if p and p["normal"] else None
        cards.append(SummaryCard(
            horizon=name,
            yhat=p and p["yhat"], lo=p and p["lo"], hi=p and p["hi"], normal=p and p["normal"],
            pct_vs_normal=pct,
            next_peak={"ts": peak["ts"], "yhat": peak["yhat"]} if peak else None,
        ))
    return SummaryOut(as_of=to_iso(origin), bank_id=label, cards=cards)
