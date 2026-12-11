"""/api/admin/* — central admin only. BE-8: alert rules. (BE-9 adds users, categories, validation rules.)
Every change goes through services/audit.py (action RULE_UPDATE).
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.codes import CHANNELS
from backend.app.db import get_db
from backend.app.models import AlertRule, User
from backend.app.schemas import AlertRuleIO
from backend.app.scope import allowed_bank_ids
from backend.app.security import require_role
from backend.app.services import audit

router = APIRouter(prefix="/admin", tags=["admin"])
central_admin = require_role("central_admin")

RULE_FIELDS = ("bank_id", "channel", "pct_increase", "min_volume", "abs_threshold", "capacity_pct")


def _rules(db: Session) -> list[AlertRule]:
    return list(db.scalars(select(AlertRule).order_by(AlertRule.id)))


@router.get("/alert-rules", response_model=list[AlertRuleIO])
def get_alert_rules(db: Session = Depends(get_db), _user: User = Depends(central_admin)) -> list[AlertRule]:
    return _rules(db)


@router.put("/alert-rules", response_model=list[AlertRuleIO])
def put_alert_rules(body: list[AlertRuleIO], db: Session = Depends(get_db),
                    user: User = Depends(central_admin)) -> list[AlertRule]:
    """Replace the whole list. Rules with an id are updated, without id created, missing ones removed.
    Exactly one default rule (bank_id and channel empty) must stay. Used by the next forecast run."""
    banks = set(allowed_bank_ids(user))
    keys = [(r.bank_id, r.channel) for r in body]
    if keys.count((None, None)) != 1:
        raise HTTPException(422, detail="exactly one default rule (no bank, no channel) is required")
    if len(set(keys)) != len(keys):
        raise HTTPException(422, detail="two rules have the same bank and channel")
    for r in body:
        if r.bank_id is not None and r.bank_id not in banks:
            raise HTTPException(422, detail=f"unknown bank_id {r.bank_id}")
        if r.channel is not None and r.channel not in CHANNELS:
            raise HTTPException(422, detail=f"unknown channel {r.channel}")

    existing = {r.id: r for r in _rules(db)}
    if any(r.id is not None and r.id not in existing for r in body):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="unknown rule id")

    def log(rule_id, field=None, old=None, new=None, comment=None):
        audit.record(db, entity_type="rule", entity_id=f"alert_rule_{rule_id}", action="RULE_UPDATE",
                     actor_user_id=user.user_id, field_changed=field,
                     old_value=None if old is None else str(old), new_value=None if new is None else str(new),
                     comment=comment)

    kept = set()
    for r in body:
        if r.id is None:
            row = AlertRule(**r.model_dump(exclude={"id"}))
            db.add(row)
            db.flush()
            log(row.id, comment=f"règle créée : {r.model_dump(exclude={'id'})}")
            kept.add(row.id)
            continue
        row = existing[r.id]
        kept.add(row.id)
        for f in RULE_FIELDS:
            new = getattr(r, f)
            if getattr(row, f) != new:
                log(row.id, f, getattr(row, f), new)
                setattr(row, f, new)
    for rule_id, row in existing.items():
        if rule_id not in kept:
            log(rule_id, comment=f"règle supprimée : bank_id={row.bank_id} channel={row.channel}")
            db.delete(row)
    db.commit()
    return _rules(db)
