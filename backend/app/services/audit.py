"""The ONLY way to write to audit_log (CLAUDE.md §7.7). APPEND-ONLY: this module only inserts.
Never add update/delete code or endpoints for audit_log.
"""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models import AuditLog
from backend.app.timeutil import now, to_iso


def _next_audit_id(db: Session) -> str:
    last = db.scalar(select(func.max(AuditLog.audit_id)))
    n = int(last.split("_")[1]) + 1 if last else 1
    return f"AUD_{n:05d}"


def record(
    db: Session,
    *,
    entity_type: str,
    entity_id: str,
    action: str,
    actor_user_id: str,
    field_changed: str | None = None,
    old_value: str | None = None,
    new_value: str | None = None,
    comment: str | None = None,
) -> AuditLog:
    """Add one audit row to the session (the caller commits, so the row lands in the same transaction)."""
    row = AuditLog(
        audit_id=_next_audit_id(db),
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        actor_user_id=actor_user_id,
        action_timestamp=to_iso(now()),
        field_changed=field_changed,
        old_value=old_value,
        new_value=new_value,
        comment=comment,
    )
    db.add(row)
    db.flush()  # so the next record() in the same transaction sees this id
    return row
