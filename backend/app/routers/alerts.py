"""BE-8 — /api/alerts and /api/alerts/{id}/ack (ARCHITECTURE.md §7.4). Scoped by scope.py.
The system never acts by itself: a person acknowledges an alert, with a comment, and it is audited.
"""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import case, or_, select
from sqlalchemy.orm import Session

from backend.app.db import get_db
from backend.app.models import Alert, ForecastRun, User
from backend.app.schemas import AckIn, AlertOut
from backend.app.scope import allowed_bank_ids, resolve_bank_ids
from backend.app.security import get_current_user
from backend.app.services import audit
from backend.app.timeutil import now, to_iso
from ml.stage6 import MODEL_VERSION

router = APIRouter(prefix="/alerts", tags=["alerts"])

PRIORITY_ORDER = case({"haute": 0, "moyenne": 1, "basse": 2}, value=Alert.priority, else_=3)


def alert_out(a: Alert) -> AlertOut:
    return AlertOut(
        alert_id=a.alert_id, run_id=a.run_id, bank_id=a.bank_id, channel=a.channel, start=a.start, end=a.end,
        horizon=a.horizon, priority=a.priority, title=a.title, reason=a.reason, suggested_action=a.suggested_action,
        pct_vs_normal=a.pct_vs_normal, capacity_pct=a.capacity_pct,
        linked_event_ids=[x for x in (a.linked_event_ids or "").split(",") if x],
        status=a.status, ack_by=a.ack_by, ack_at=a.ack_at, ack_comment=a.ack_comment,
    )


@router.get("", response_model=list[AlertOut])
def list_alerts(
    bank_id: str | None = Query(None, description="BNK_01..05 or ALL (central admin). Default: your scope"),
    status_: Literal["nouvelle", "prise_en_compte", "remplacee"] | None = Query(None, alias="status"),
    priority: Literal["haute", "moyenne", "basse"] | None = None,
    horizon: Literal["1h", "24h", "168h"] | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[AlertOut]:
    """Newest run first, then by priority (haute first) and start time."""
    _, bank_ids = resolve_bank_ids(user, bank_id)  # 403 outside scope
    catboost_runs = select(ForecastRun.run_id).where(ForecastRun.model_version == MODEL_VERSION)
    q = select(Alert).where(
        Alert.bank_id.in_(bank_ids), or_(Alert.status != "nouvelle", Alert.run_id.in_(catboost_runs)),
    )
    if status_:
        q = q.where(Alert.status == status_)
    if priority:
        q = q.where(Alert.priority == priority)
    if horizon:
        q = q.where(Alert.horizon == horizon)
    q = q.order_by(Alert.run_id.desc(), PRIORITY_ORDER, Alert.start, Alert.alert_id)
    return [alert_out(a) for a in db.scalars(q)]


@router.post("/{alert_id}/ack", response_model=AlertOut)
def ack_alert(alert_id: str, body: AckIn, db: Session = Depends(get_db),
              user: User = Depends(get_current_user)) -> AlertOut:
    """Mark as "prise en compte" (taken into account). 404 outside scope, 409 if not new any more."""
    comment = body.comment.strip()
    if not comment:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="a comment is required")
    a = db.get(Alert, alert_id)
    if a is None or a.bank_id not in allowed_bank_ids(user):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Alert not found")
    if a.status != "nouvelle":
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Only new alerts can be acknowledged")
    a.status, a.ack_by, a.ack_at, a.ack_comment = "prise_en_compte", user.user_id, to_iso(now()), comment
    audit.record(db, entity_type="alert", entity_id=a.alert_id, action="ACK", actor_user_id=user.user_id,
                 field_changed="status", old_value="nouvelle", new_value="prise_en_compte", comment=comment)
    db.commit()
    return alert_out(a)
