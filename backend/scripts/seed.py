"""BE-2: (re)build backend/app.db from data/raw/*.csv.

    python -m backend.scripts.seed

DROPS and recreates every table, then loads: banks, users (password = DEMO_PASSWORD from .env), transactions
(duplicates removed, feed gaps kept as NULL), event categories, calendar + declared events, the audit log,
default validation rules and default alert rules. Safe to run again at any time (e.g. to reset the demo).
"""
import time

import numpy as np
import pandas as pd
from sqlalchemy import func, insert, select

from backend.app.codes import CALENDAR_EFFECT_GROUP, CHANNELS, code, slug
from backend.app.config import ROOT, settings
from backend.app.db import Base, SessionLocal, engine
from backend.app.models import (AlertRule, AuditLog, Bank, Event, EventCategory, TransactionHourly, User,
                                ValidationRule)
from backend.app.security import hash_password
from backend.app.timeutil import to_iso

RAW = ROOT / "data" / "raw"


def read(name: str) -> pd.DataFrame:
    return pd.read_csv(RAW / name, encoding="utf-8")


def none_if_nan(v):
    if v is None:
        return None
    if isinstance(v, float) and np.isnan(v):
        return None
    return v


def records(df: pd.DataFrame) -> list[dict]:
    """DataFrame -> list of dicts with NaN replaced by None."""
    return [{k: none_if_nan(v) for k, v in row.items()} for row in df.to_dict("records")]


def seed_banks(db):
    b = read("banks.csv")
    rows = [{
        "bank_id": r.bank_id, "name": r.bank_name, "bank_type": r.bank_type, "market_share": r.market_share,
        "annual_growth_rate": r.annual_growth_rate, "capacity_tx_per_hour": int(r.capacity_tx_per_hour),
        "primary_regions": r.primary_regions, "weight_centre": r.weight_Centre, "weight_ouest": r.weight_Ouest,
        "weight_est": r.weight_Est, "weight_sud": r.weight_Sud,
        **{f"launch_{ch.lower()}": to_iso(getattr(r, f"launch_{ch}")) for ch in CHANNELS},
    } for r in b.itertuples()]
    db.execute(insert(Bank), rows)
    return len(rows)


def seed_users(db):
    if settings.demo_password in ("", "change-me"):
        print("  WARNING: DEMO_PASSWORD is the placeholder from .env.example - set a real one in .env")
    pw_hash = hash_password(settings.demo_password)  # same demo password for all 16 test accounts
    u = read("users.csv")
    rows = [{"user_id": r.user_id, "role": code(r.role), "bank_id": none_if_nan(r.bank_id), "full_name": r.full_name,
             "email": r.email, "password_hash": pw_hash, "active": True, "created_at": to_iso(r.created_at)}
            for r in u.itertuples()]
    db.execute(insert(User), rows)
    return len(rows)


def seed_transactions(db):
    tx = read("transactions_hourly_train.csv")
    before = len(tx)
    tx = tx.drop_duplicates(["timestamp_hour", "bank_id", "channel"])  # DATA_NOTES trap #1
    tx = tx.rename(columns={"timestamp_hour": "ts"})
    rows = records(tx[["ts", "bank_id", "channel", "tx_count", "approved_count", "declined_count", "amount_dzd"]])
    for i in range(0, len(rows), 50_000):
        db.execute(insert(TransactionHourly), rows[i:i + 50_000])
    print(f"  transactions: {before} rows in CSV, {before - len(tx)} duplicates removed, "
          f"{int(tx.tx_count.isna().sum())} feed-gap rows kept as NULL")
    return len(rows)


def seed_categories(db, cal, dec):
    rows = [{"code": slug(c), "label_fr": c, "effect_group": CALENDAR_EFFECT_GROUP.get(c, "other"), "source": "calendar"}
            for c in sorted(cal.category.unique())]
    rows += [{"code": slug(c), "label_fr": c, "effect_group": "declared_uplift", "source": "declared"}
             for c in sorted(dec.event_type.unique())]
    db.execute(insert(EventCategory), rows)
    return len(rows)


def seed_events(db, cal, dec, aud):
    created = aud[aud.action == "CREATE"].set_index("entity_id").action_timestamp
    updated = aud.groupby("entity_id").action_timestamp.max()
    rows = [{
        "event_id": r.event_id, "source": "calendar", "bank_id": None, "title": r.title, "category": slug(r.category),
        "start": to_iso(r.start_datetime), "end": to_iso(r.end_datetime), "scope": r.scope,
        "channels": r.channels_concerned, "impact": code(r.expected_impact), "description": r.description,
        "source_comment": r.source, "status": code(r.validation_status), "visibility": "public",
        "confidence": float(r.confidence_level), "created_by": r.responsible_user, "responsible_user": r.responsible_user,
        "validated_by": None, "validated_at": None,
        "created_at": to_iso(created[r.event_id]), "updated_at": to_iso(updated[r.event_id]),
    } for r in cal.itertuples()]
    rows += [{
        "event_id": r.declared_event_id, "source": "declared", "bank_id": r.bank_id, "title": r.title,
        "category": slug(r.event_type), "start": to_iso(r.start_datetime), "end": to_iso(r.end_datetime),
        "scope": "national", "channels": r.channels_concerned, "impact": code(r.declared_impact),
        "description": r.description, "source_comment": "", "status": code(r.validation_status),
        "visibility": code(r.visibility), "confidence": None, "created_by": r.created_by,
        "responsible_user": r.created_by, "validated_by": none_if_nan(r.validated_by),
        "validated_at": to_iso(none_if_nan(r.validated_at)), "created_at": to_iso(r.declared_at),
        "updated_at": to_iso(updated.get(r.declared_event_id, r.declared_at)),
    } for r in dec.itertuples()]
    db.execute(insert(Event), rows)
    return len(rows)


# The CSV's audit comments contain raw visibility codes ("Déclaration initiale (soumis_validation) : ...").
# The UI must never show a raw code (CLAUDE.md §6), so they are written with their French label, the same
# wording as frontend/src/i18n/fr.js `visibility` (BUG-03). Only the comment text changes, nothing else.
VISIBILITY_FR = {
    "publie_immediatement": "publié immédiatement",
    "soumis_validation": "soumis à validation",
    "organisation_uniquement": "ma banque uniquement",
}


def readable_comment(text):
    if text is None:
        return None
    for raw, label in VISIBILITY_FR.items():
        text = text.replace(f"({raw})", f"({label})")
    return text


def seed_audit(db, aud):
    rows = [{
        "audit_id": r.audit_id, "entity_type": r.entity_type, "entity_id": r.entity_id, "action": r.action,
        "actor_user_id": r.actor_user_id, "action_timestamp": to_iso(r.action_timestamp),
        "field_changed": none_if_nan(r.field_changed),
        "old_value": code(none_if_nan(r.old_value)), "new_value": code(none_if_nan(r.new_value)),
        "comment": readable_comment(none_if_nan(r.comment)),
    } for r in aud.itertuples()]
    db.execute(insert(AuditLog), rows)
    return len(rows)


# Default rules = what we observed in declared_events.csv (DATA_NOTES.md §6, ARCHITECTURE.md §5.3)
VALIDATION_RULES = [
    ("bank_admin", "organisation_uniquement", "eleve", "bank_admin"),
    ("bank_user", "organisation_uniquement", None, "bank_admin"),
    ("bank_admin", "publie_immediatement", "moyen", "central_admin"),
    ("bank_user", "publie_immediatement", "faible", "central_admin"),
    ("bank_admin", "soumis_validation", None, "central_admin"),
    ("bank_user", "soumis_validation", None, "central_admin"),
]


def seed_rules(db):
    db.execute(insert(ValidationRule), [{"role": r, "visibility": v, "max_impact_auto": m, "validator_role": val}
                                        for r, v, m, val in VALIDATION_RULES])
    db.execute(insert(AlertRule), [{"bank_id": None, "channel": None, "pct_increase": 30.0, "min_volume": 100.0,
                                    "abs_threshold": None, "capacity_pct": 85.0}])
    return len(VALIDATION_RULES), 1


def main():
    t0 = time.time()
    print(f"database: {settings.database_url_abs}")
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    cal, dec, aud = read("calendar_events.csv"), read("declared_events.csv"), read("event_audit_log.csv")
    with SessionLocal.begin() as db:  # one transaction: all or nothing
        print(f"  banks: {seed_banks(db)}")
        print(f"  users: {seed_users(db)}")
        print(f"  transactions: {seed_transactions(db)} rows loaded")
        print(f"  event categories: {seed_categories(db, cal, dec)}")
        print(f"  events: {seed_events(db, cal, dec, aud)}")
        print(f"  audit log: {seed_audit(db, aud)}")
        vr, ar = seed_rules(db)
        print(f"  validation rules: {vr} · alert rules: {ar}")
    with SessionLocal() as db:  # quick check
        n = db.scalar(select(func.count()).select_from(TransactionHourly))
        print(f"done in {time.time() - t0:.1f}s - transactions in DB: {n}")


if __name__ == "__main__":
    main()
