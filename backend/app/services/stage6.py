"""Translate the backend's bank-scoped events into the Stage 6 runtime schema."""

from datetime import datetime

import pandas as pd
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from backend.app.codes import IMPACTS, STATUSES, VISIBILITY, code
from backend.app.models import AuditLog, Bank, Event, EventCategory, TransactionHourly
from backend.app.timeutil import to_iso
from ml import stage6

STATUSES_FR = {value: key for key, value in STATUSES.items()}
IMPACTS_FR = {value: key for key, value in IMPACTS.items()}
VISIBILITY_FR = {value: key for key, value in VISIBILITY.items()}
AUDIT_FIELDS = {
    "start": "start_datetime", "end": "end_datetime", "channels": "channels_concerned",
    "status": "validation_status", "confidence": "confidence_level",
}


def _audit_value(field, value, categories):
    if field == "validation_status":
        return STATUSES_FR.get(value, value)
    if field in ("expected_impact", "declared_impact"):
        return IMPACTS_FR.get(value, value)
    if field in ("category", "event_type"):
        return categories.get(value, value)
    if field == "confidence_level":
        return float(value) if value is not None else 0.0
    return value


def forecast(db: Session, bank: Bank, as_of: datetime):
    """Build model inputs using the shared calendar and the bank's own data."""
    events = list(db.scalars(select(Event).where(or_(Event.source == "calendar", Event.bank_id == bank.bank_id))))
    categories = dict(db.execute(select(EventCategory.code, EventCategory.label_fr)).all())
    by_id = {e.event_id: e for e in events}
    calendar, declarations = [], []
    for e in events:
        common = {
            "title": e.title, "start_datetime": e.start, "end_datetime": e.end,
            "channels_concerned": e.channels, "validation_status": STATUSES_FR[e.status],
        }
        if e.source == "calendar":
            calendar.append({
                **common, "event_id": e.event_id, "category": categories[e.category],
                "scope": e.scope, "expected_impact": IMPACTS_FR[e.impact],
                "confidence_level": e.confidence if e.confidence is not None else 0.0,
            })
        else:
            declarations.append({
                **common, "declared_event_id": e.event_id, "bank_id": e.bank_id,
                "event_type": categories[e.category], "declared_impact": IMPACTS_FR[e.impact],
                "visibility": VISIBILITY_FR[e.visibility], "declared_at": e.created_at,
            })

    actions = []
    for row in db.scalars(select(AuditLog).where(
        AuditLog.entity_id.in_(by_id), AuditLog.entity_type.in_(("calendar_event", "declared_event")),
    )):
        field = AUDIT_FIELDS.get(row.field_changed, row.field_changed)
        is_calendar = by_id[row.entity_id].source == "calendar"
        if field == "impact":
            field = "expected_impact" if is_calendar else "declared_impact"
        if field == "category" and not is_calendar:
            field = "event_type"
        actions.append({
            "audit_id": row.audit_id, "entity_id": row.entity_id, "action": row.action,
            "action_timestamp": row.action_timestamp, "field_changed": field,
            "old_value": _audit_value(field, row.old_value, categories),
        })

    history = None
    if not stage6.uses_saved_features(as_of):
        tx = TransactionHourly
        query = select(tx.bank_id, tx.channel, tx.ts.label("timestamp_hour"), tx.tx_count, tx.declined_count).where(
            tx.bank_id == bank.bank_id, tx.ts <= to_iso(min(as_of, stage6.RELEASE_ORIGIN)),
        )
        history = pd.read_sql(query, db.connection())
    points, effects = stage6.forecast(
        as_of=as_of, bank=stage6.bank_metadata().loc[[bank.bank_id]], calendar=pd.DataFrame(calendar),
        declarations=pd.DataFrame(declarations),
        audit=pd.DataFrame(actions, columns=[
            "audit_id", "entity_id", "action", "action_timestamp", "field_changed", "old_value",
        ]), history=history,
    )
    for effect in effects:
        effect["status"] = code(effect["status"])
    return points, effects
