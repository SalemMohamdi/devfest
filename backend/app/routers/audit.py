"""BE-9 — GET /api/audit (ARCHITECTURE.md §5.1, §7.5). READ ONLY: there is no route to change or delete audit rows.

- central admin: every row
- bank admin: rows about their own bank's entities (its declared events, alerts, forecast runs, users, deviation reviews)
- bank user: 403 (they see the history of their own events through GET /events/{id}/history)
"""
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select, union
from sqlalchemy.orm import Session

from backend.app.db import get_db
from backend.app.models import Alert, AuditLog, DeviationReview, Event, ForecastRun, User
from backend.app.schemas import AuditOut
from backend.app.security import get_current_user
from backend.app.timeutil import parse_iso, to_iso

router = APIRouter(tags=["audit"])


def _iso(value: str, name: str) -> str:
    try:
        return to_iso(parse_iso(value))
    except ValueError:
        raise HTTPException(422, detail=f"{name} must be ISO 8601") from None


@router.get("/audit", response_model=list[AuditOut])
def list_audit(
    entity_id: str | None = None,
    actor: str | None = Query(None, description="actor_user_id"),
    action: str | None = Query(None, description="CREATE, APPROVE, REJECT, ACK, RULE_UPDATE, FORECAST_RUN..."),
    start: str | None = None,
    end: str | None = None,
    limit: int = Query(500, ge=1, le=5000),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[AuditLog]:
    """Newest first."""
    if user.role == "bank_user":
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="The audit log is for administrators")

    q = select(AuditLog)
    if user.role == "bank_admin":  # scope: entities that belong to the admin's bank
        b = user.bank_id
        own = union(
            select(Event.event_id).where(Event.bank_id == b),
            select(Alert.alert_id).where(Alert.bank_id == b),
            select(ForecastRun.run_id).where(ForecastRun.bank_ids == b),
            select(User.user_id).where(User.bank_id == b),
            select(DeviationReview.deviation_id).where(DeviationReview.bank_id == b),
        )
        q = q.where(AuditLog.entity_id.in_(own))
    if entity_id:
        q = q.where(AuditLog.entity_id == entity_id)
    if actor:
        q = q.where(AuditLog.actor_user_id == actor)
    if action:
        q = q.where(AuditLog.action == action)
    if start:
        q = q.where(AuditLog.action_timestamp >= _iso(start, "start"))
    if end:
        q = q.where(AuditLog.action_timestamp <= _iso(end, "end"))
    q = q.order_by(AuditLog.action_timestamp.desc(), AuditLog.audit_id.desc()).limit(limit)
    return list(db.scalars(q))
