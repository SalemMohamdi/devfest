"""/api/admin/* — central admin only (require_role -> 403 for everyone else).
BE-8: alert rules. BE-9: users, categories, validation rules.
Every change goes through services/audit.py (RULE_UPDATE, USER_CREATE, UPDATE). Nothing is ever deleted
except alert rules: users are deactivated (active=false).
"""
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.codes import CHANNELS, IMPACT_ORDER, slug
from backend.app.config import settings
from backend.app.db import get_db
from backend.app.models import AlertRule, EventCategory, User, ValidationRule
from backend.app.schemas import (AdminUserIn, AdminUserOut, AdminUserPatch, AlertRuleIO, CategoryIO,
                                 ValidationRuleIO)
from backend.app.scope import allowed_bank_ids
from backend.app.security import hash_password, require_role
from backend.app.services import audit, forecasting
from backend.app.timeutil import now, to_iso

router = APIRouter(prefix="/admin", tags=["admin"])
central_admin = require_role("central_admin")

RULE_FIELDS = ("bank_id", "channel", "pct_increase", "min_volume", "abs_threshold", "capacity_pct")


def _rules(db: Session) -> list[AlertRule]:
    return list(db.scalars(select(AlertRule).order_by(AlertRule.id)))


@router.get("/alert-rules", response_model=list[AlertRuleIO])
def get_alert_rules(db: Session = Depends(get_db), _user: User = Depends(central_admin)) -> list[AlertRule]:
    return _rules(db)


@router.put("/alert-rules", response_model=list[AlertRuleIO])
def put_alert_rules(body: list[AlertRuleIO], background: BackgroundTasks, db: Session = Depends(get_db),
                    user: User = Depends(central_admin)) -> list[AlertRule]:
    """Replace the whole list. Rules with an id are updated, without id created, missing ones removed.
    Exactly one default rule (bank_id and channel empty) must stay. All banks' forecasts and alerts are then
    re-run automatically with the new rules (in the background)."""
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
    background.add_task(forecasting.refresh_after_change, user.user_id, forecasting.affected_banks(db),
                        "règles d'alerte modifiées")
    return _rules(db)


# ================================================================ users
ROLES = ("central_admin", "bank_admin", "bank_user")


def _check_role_bank(user: User, role: str, bank_id: str | None) -> None:
    if role not in ROLES:
        raise HTTPException(422, detail=f"role must be one of {ROLES}")
    if role == "central_admin" and bank_id is not None:
        raise HTTPException(422, detail="a central admin has no bank")
    if role != "central_admin" and bank_id not in allowed_bank_ids(user):
        raise HTTPException(422, detail="a bank role needs a valid bank_id")


def _log_user(db: Session, actor: User, user_id: str, action: str, field=None, old=None, new=None, comment=None):
    audit.record(db, entity_type="user", entity_id=user_id, action=action, actor_user_id=actor.user_id,
                 field_changed=field, old_value=None if old is None else str(old),
                 new_value=None if new is None else str(new), comment=comment)


@router.get("/users", response_model=list[AdminUserOut])
def list_users(db: Session = Depends(get_db), _user: User = Depends(central_admin)) -> list[User]:
    return list(db.scalars(select(User).order_by(User.user_id)))


@router.post("/users", response_model=AdminUserOut, status_code=status.HTTP_201_CREATED)
def create_user(body: AdminUserIn, db: Session = Depends(get_db), user: User = Depends(central_admin)) -> User:
    """Password = the one given, or DEMO_PASSWORD from .env (never hard-coded)."""
    if db.get(User, body.user_id) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="user_id already exists")
    _check_role_bank(user, body.role, body.bank_id)
    new = User(user_id=body.user_id, role=body.role, bank_id=body.bank_id, full_name=body.full_name.strip(),
               email=body.email.strip(), password_hash=hash_password(body.password or settings.demo_password),
               active=True, created_at=to_iso(now()))
    db.add(new)
    db.flush()
    _log_user(db, user, new.user_id, "USER_CREATE", comment=f"{new.role} {new.bank_id or ''}".strip())
    db.commit()
    return new


@router.patch("/users/{user_id}", response_model=AdminUserOut)
def patch_user(user_id: str, body: AdminUserPatch, db: Session = Depends(get_db),
               user: User = Depends(central_admin)) -> User:
    """Change role / bank / name / email / password, or deactivate (no delete). One audit row per field.
    A central admin can't deactivate or demote themself (nobody would be left to administer)."""
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="User not found")
    changes = body.model_dump(exclude_unset=True)
    if target.user_id == user.user_id and (changes.get("active") is False or changes.get("role", user.role) != user.role):
        raise HTTPException(400, detail="you can't deactivate or demote your own account")

    role = changes.get("role") or target.role
    bank_id = changes["bank_id"] if "bank_id" in changes else target.bank_id
    if role == "central_admin" and "bank_id" not in changes:
        bank_id = None
    if "role" in changes or "bank_id" in changes:
        _check_role_bank(user, role, bank_id)
        changes["role"], changes["bank_id"] = role, bank_id

    for field, value in changes.items():
        if value is None and field not in ("bank_id",):
            continue
        if field == "password":
            target.password_hash = hash_password(value)
            _log_user(db, user, target.user_id, "UPDATE", "password", comment="mot de passe modifié")  # never the value
            continue
        if isinstance(value, str):
            value = value.strip()
        old = getattr(target, field)
        if old != value:
            setattr(target, field, value)
            _log_user(db, user, target.user_id, "UPDATE", field, old, value)
    db.commit()
    return target


# ================================================================ categories
EFFECT_GROUPS = ("ramadan", "pre_eid", "eid_day", "religious_minor", "public_holiday", "pay_period", "pensions",
                 "school_start", "sport", "commercial_sale", "tourism", "admin_deadline",
                 "by_title", "declared_uplift")  # ARCHITECTURE.md §3.6 (+ the two seeded meta-groups)


@router.get("/categories", response_model=list[CategoryIO])
def list_categories(db: Session = Depends(get_db), _user: User = Depends(central_admin)) -> list[EventCategory]:
    return list(db.scalars(select(EventCategory).order_by(EventCategory.source, EventCategory.code)))


@router.post("/categories", response_model=CategoryIO, status_code=status.HTTP_201_CREATED)
def create_category(body: CategoryIO, db: Session = Depends(get_db),
                    user: User = Depends(central_admin)) -> EventCategory:
    """New event category, mapped by the admin to one effect group (used by the ML model)."""
    if body.source not in ("calendar", "declared"):
        raise HTTPException(422, detail="source must be calendar or declared")
    if body.effect_group not in EFFECT_GROUPS:
        raise HTTPException(422, detail=f"effect_group must be one of {EFFECT_GROUPS}")
    code = body.code or slug(body.label_fr)
    if not code or db.get(EventCategory, code) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=f"category {code} already exists")
    cat = EventCategory(code=code, label_fr=body.label_fr.strip(), effect_group=body.effect_group, source=body.source)
    db.add(cat)
    audit.record(db, entity_type="rule", entity_id=f"category_{code}", action="RULE_UPDATE",
                 actor_user_id=user.user_id, field_changed="effect_group", new_value=cat.effect_group,
                 comment=f"catégorie créée : {cat.label_fr} ({cat.source})")
    db.commit()
    return cat


# ================================================================ validation rules
VALIDATORS = {"publie_immediatement": ("central_admin",), "soumis_validation": ("central_admin",),
              "organisation_uniquement": ("bank_admin", "central_admin")}


@router.get("/validation-rules", response_model=list[ValidationRuleIO])
def get_validation_rules(db: Session = Depends(get_db), _user: User = Depends(central_admin)) -> list[ValidationRule]:
    return list(db.scalars(select(ValidationRule).order_by(ValidationRule.id)))


@router.put("/validation-rules", response_model=list[ValidationRuleIO])
def put_validation_rules(body: list[ValidationRuleIO], db: Session = Depends(get_db),
                         user: User = Depends(central_admin)) -> list[ValidationRule]:
    """Update max_impact_auto / validator_role of the listed rules (role and visibility are fixed).
    Safety: `soumis_validation` always goes to a human (max_impact_auto must stay empty)."""
    rows = {r.id: r for r in db.scalars(select(ValidationRule))}
    for r in body:
        row = rows.get(r.id)
        if row is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"unknown rule id {r.id}")
        if (r.role, r.visibility) != (row.role, row.visibility):
            raise HTTPException(422, detail="role and visibility of a rule can't be changed")
        if r.max_impact_auto is not None and r.max_impact_auto not in IMPACT_ORDER:
            raise HTTPException(422, detail="max_impact_auto must be faible, moyen, eleve or empty")
        if row.visibility == "soumis_validation" and r.max_impact_auto is not None:
            raise HTTPException(422, detail="soumis_validation always needs a human validation")
        if r.validator_role not in VALIDATORS.get(row.visibility, ("central_admin",)):
            raise HTTPException(422, detail=f"validator_role not allowed for {row.visibility}")
        for field in ("max_impact_auto", "validator_role"):
            old, new = getattr(row, field), getattr(r, field)
            if old != new:
                setattr(row, field, new)
                audit.record(db, entity_type="rule", entity_id=f"validation_rule_{row.id}", action="RULE_UPDATE",
                             actor_user_id=user.user_id, field_changed=field, old_value=old, new_value=new,
                             comment=f"{row.role} / {row.visibility}")
    db.commit()
    return list(db.scalars(select(ValidationRule).order_by(ValidationRule.id)))
