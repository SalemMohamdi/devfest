"""Adapter between our database and the CatBoost ensemble (ml_catboost/model.py), used when FORECAST_MODEL=catboost.

The model reads events in the raw CSV vocabulary (accented French statuses, category labels, CSV column names);
the database stores ASCII codes (CLAUDE.md §6). This file translates, in one place, and decides WHICH events
the model gets for bank X — the challenge rules, enforced here like in forecasting._counting_events:
- the shared calendar (confirme / estime count, propose only feeds the "si approuvé" curve);
- bank X's OWN declarations only (approuve counts, en_attente only the scenario, rejete never — the model
  ignores rejected events). Another bank's declared event is never passed (§7.5, §7.8).
Adapted from the team's backend/app/services/stage6.py (preparing-integration branch). No PostgreSQL.
"""
import logging
from datetime import datetime

import pandas as pd
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from backend.app.codes import IMPACTS, STATUSES, VISIBILITY
from backend.app.models import AuditLog, Event, EventCategory, TransactionHourly
from backend.app.timeutil import to_iso

log = logging.getLogger(__name__)

STATUSES_FR = {v: k for k, v in STATUSES.items()}      # "confirme" -> "confirmé"
IMPACTS_FR = {v: k for k, v in IMPACTS.items()}        # "eleve" -> "élevé"
VISIBILITY_FR = {v: k for k, v in VISIBILITY.items()}  # "publie_immediatement" -> "publié_immédiatement"
# field names in our audit rows (app-made rows use DB column names) -> CSV column names
AUDIT_FIELDS = {"start": "start_datetime", "end": "end_datetime", "channels": "channels_concerned",
                "status": "validation_status", "confidence": "confidence_level"}
CALENDAR_COLUMNS = ["event_id", "title", "category", "start_datetime", "end_datetime", "scope", "channels_concerned",
                    "expected_impact", "validation_status", "confidence_level"]
DECLARED_COLUMNS = ["declared_event_id", "bank_id", "title", "event_type", "start_datetime", "end_datetime",
                    "channels_concerned", "declared_impact", "visibility", "validation_status", "declared_at"]
AUDIT_COLUMNS = ["audit_id", "entity_id", "action", "action_timestamp", "field_changed", "old_value"]


def _old_value(field: str, value, categories: dict[str, str]):
    if field == "validation_status":
        return STATUSES_FR.get(value, value)
    if field in ("expected_impact", "declared_impact"):
        return IMPACTS_FR.get(value, value)
    if field in ("category", "event_type"):
        return categories.get(value, value)
    if field == "confidence_level":
        return float(value) if value not in (None, "", "None") else 0.0
    return value


def model_inputs(db: Session, bank_id: str) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """(calendar, declarations, audit) frames for bank X, in the CSV vocabulary the model was trained on."""
    from ml_catboost.events import CALENDAR, DECLARED  # categories the model knows

    events = list(db.scalars(select(Event).where(or_(Event.source == "calendar", Event.bank_id == bank_id))))
    categories = dict(db.execute(select(EventCategory.code, EventCategory.label_fr)).all())
    calendar, declarations, kept = [], [], {}
    for e in events:
        label = categories.get(e.category, e.category)
        if label not in (CALENDAR if e.source == "calendar" else DECLARED):
            # A category created later in Administration: the model has no feature for it.
            log.warning("CatBoost: %s has category %r unknown to the model, not used", e.event_id, e.category)
            continue
        common = {"title": e.title, "start_datetime": e.start, "end_datetime": e.end,
                  "channels_concerned": e.channels, "validation_status": STATUSES_FR.get(e.status, e.status)}
        if e.source == "calendar":
            calendar.append({**common, "event_id": e.event_id, "category": label, "scope": e.scope,
                             "expected_impact": IMPACTS_FR[e.impact],
                             "confidence_level": e.confidence if e.confidence is not None else 0.0})
        else:
            declarations.append({**common, "declared_event_id": e.event_id, "bank_id": e.bank_id,
                                 "event_type": label, "declared_impact": IMPACTS_FR[e.impact],
                                 "visibility": VISIBILITY_FR.get(e.visibility, e.visibility),
                                 "declared_at": e.created_at})
        kept[e.event_id] = e

    actions = []
    for row in db.scalars(select(AuditLog).where(
            AuditLog.entity_id.in_(kept), AuditLog.entity_type.in_(("calendar_event", "declared_event")))):
        is_calendar = kept[row.entity_id].source == "calendar"
        field = AUDIT_FIELDS.get(row.field_changed, row.field_changed)
        if field == "impact":
            field = "expected_impact" if is_calendar else "declared_impact"
        if field == "category" and not is_calendar:
            field = "event_type"
        actions.append({"audit_id": row.audit_id, "entity_id": row.entity_id, "action": row.action,
                        "action_timestamp": row.action_timestamp, "field_changed": field,
                        "old_value": _old_value(field, row.old_value, categories)})
    return (pd.DataFrame(calendar, columns=CALENDAR_COLUMNS), pd.DataFrame(declarations, columns=DECLARED_COLUMNS),
            pd.DataFrame(actions, columns=AUDIT_COLUMNS))


def forecast_bank(
    db: Session, bank_id: str, as_of: datetime, *, preview_event_id: str | None = None,
    preview_changes: dict | None = None,
) -> tuple[pd.DataFrame, list[dict]]:
    """Points + explanations of one bank. Raises ml_catboost.model.CatBoostUnavailable when the model can't
    answer (replay origin, missing file): the caller then uses LightGBM."""
    from ml_catboost import model as cb
    from ml_catboost.events import IMPACT

    calendar, declarations, audit = model_inputs(db, bank_id)
    event_preview = None
    if preview_event_id is not None:
        changes = None
        if preview_changes is not None:
            changes = {key: pd.Timestamp(preview_changes[key]).value for key in ("start", "end") if key in preview_changes}
            if "status" in preview_changes:
                changes["status"] = STATUSES_FR[preview_changes["status"]]
            if "impact" in preview_changes:
                changes["impact"] = IMPACT[IMPACTS_FR[preview_changes["impact"]]]
            if "confidence" in preview_changes:
                changes["confidence"] = preview_changes["confidence"]
        event_preview = (preview_event_id, changes)
    history = None if cb.is_live(as_of) else replay_history(db, bank_id, as_of)
    points, effects = cb.forecast(as_of=pd.Timestamp(as_of), bank_id=bank_id, calendar=calendar,
                                  declarations=declarations, audit=audit, history=history, event_preview=event_preview)
    for effect in effects:  # accented status from the model -> DB/API code
        effect["status"] = STATUSES.get(effect["status"], effect["status"])
    return points, effects


def replay_history(db: Session, bank_id: str, as_of: datetime) -> pd.DataFrame:
    """Transactions known at the replay origin, in the model's input format."""
    tx = TransactionHourly
    return pd.read_sql(
        select(tx.bank_id, tx.channel, tx.ts.label("timestamp_hour"), tx.tx_count, tx.declined_count)
        .where(tx.bank_id == bank_id, tx.ts <= to_iso(as_of)), db.connection(),
    )
