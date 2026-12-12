"""BE-6/BE-7 — /api/events: list, detail, create, patch, pending, approve, reject, history (ARCHITECTURE.md §7.3).

- Visibility: scope.can_see_event only. Invisible event -> 404 (we don't reveal it exists).
- Status of a declared event: services/validation.py rules only (the client never chooses it).
- Every create / changed field / approve / reject -> one row through services/audit.py.
- Who may validate or preview approval: services/validation.can_validate.
- Approving re-runs the forecast of the event's bank.
"""
import logging
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.codes import CHANNELS, IMPACT_ORDER
from backend.app.db import get_db
from backend.app.models import AuditLog, Event, EventCategory, User
from backend.app.schemas import (ApprovalPreviewOut, ApproveIn, AuditOut, CalendarWhatIfOut, EventIn,
                                 EventOut, EventPatch, RejectIn)
from backend.app.scope import can_see_event, resolve_bank_ids
from backend.app.security import get_current_user
from backend.app.services import audit, forecasting, validation
from backend.app.timeutil import now, parse_iso, to_iso

log = logging.getLogger(__name__)
router = APIRouter(prefix="/events", tags=["events"])

CALENDAR_STATUSES = ("confirme", "estime", "propose")
DECLARED_VISIBILITIES = ("publie_immediatement", "soumis_validation", "organisation_uniquement")
# changed field -> audit action (labels in frontend/src/i18n/fr.js)
FIELD_ACTION = {"start": "UPDATE_DATES", "end": "UPDATE_DATES", "impact": "UPDATE_IMPACT"}
# DB column -> name used in audit_log (same names as the 249 seeded rows from event_audit_log.csv)
AUDIT_FIELD = {"status": "validation_status"}


# ---------------------------------------------------------------- helpers
def event_out(user: User, e: Event, rule_applied: str | None = None) -> EventOut:
    return EventOut(
        event_id=e.event_id, source=e.source, bank_id=e.bank_id, title=e.title, category=e.category,
        start=e.start, end=e.end, scope=e.scope, channels=e.channel_list, impact=e.impact,
        description=e.description or "", source_comment=e.source_comment or "", status=e.status,
        visibility=e.visibility, confidence=e.confidence, created_by=e.created_by,
        responsible_user=e.responsible_user, validated_by=e.validated_by, validated_at=e.validated_at,
        created_at=e.created_at, updated_at=e.updated_at,
        can_edit=validation.can_edit(user, e), can_validate=validation.can_validate(user, e),
        rule_applied=rule_applied,
    )


def get_visible_event(db: Session, user: User, event_id: str) -> Event:
    """The event, or 404 if it doesn't exist OR the user may not see it (same answer on purpose)."""
    e = db.get(Event, event_id)
    if e is None or not can_see_event(user, e):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Event not found")
    return e


def _bad(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=detail)


def _iso(value: str, name: str) -> str:
    try:
        return to_iso(parse_iso(value))
    except ValueError:
        raise _bad(f"{name} must be ISO 8601") from None


def _channels(values: list[str]) -> str:
    if any(c not in CHANNELS for c in values):
        raise _bad(f"channels must be among {CHANNELS}")
    return ",".join(dict.fromkeys(values))  # keep order, drop duplicates


def _check_category(db: Session, code: str, source: str) -> None:
    cat = db.get(EventCategory, code)
    if cat is None or cat.source != source:
        raise _bad(f"unknown category for a {source} event: {code}")


def _check_impact(impact: str) -> None:
    if impact not in IMPACT_ORDER:
        raise _bad("impact must be faible, moyen or eleve")


def _next_id(db: Session, prefix: str) -> str:
    last = db.scalar(select(func.max(Event.event_id)).where(Event.event_id.like(f"{prefix}_%")))
    return f"{prefix}_{int(last.split('_')[1]) + 1 if last else 1:04d}"


def _entity_type(e: Event) -> str:
    return "calendar_event" if e.source == "calendar" else "declared_event"


# ---------------------------------------------------------------- routes
@router.get("", response_model=list[EventOut])
def list_events(
    start: str | None = Query(None, description="events ending after this time"),
    end: str | None = Query(None, description="events starting before this time"),
    source: str | None = Query(None, description="calendar | declared"),
    category: str | None = None,
    channel: str | None = None,
    status_: str | None = Query(None, alias="status"),
    bank_id: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[EventOut]:
    q = select(Event).order_by(Event.start, Event.event_id)
    if start:
        q = q.where(Event.end >= _iso(start, "start"))
    if end:
        q = q.where(Event.start <= _iso(end, "end"))
    if source:
        q = q.where(Event.source == source)
    if category:
        q = q.where(Event.category == category)
    if status_:
        q = q.where(Event.status == status_)
    if bank_id:
        q = q.where(Event.bank_id == bank_id)
    events = [e for e in db.scalars(q) if can_see_event(user, e)]  # isolation: scope.py only
    if channel:
        events = [e for e in events if channel in e.channel_list]
    return [event_out(user, e) for e in events]


# Declared BEFORE "/{event_id}", otherwise "pending" would be read as an event id.
@router.get("/pending", response_model=list[EventOut])
def pending_events(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> list[EventOut]:
    """Validation queue: pending events THIS user may approve/reject (central admin: all; bank admin:
    own bank's organisation_uniquement events). Bank users are not validators -> 403."""
    if user.role == validation.BANK_USER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Only validators have a validation queue")
    q = select(Event).where(Event.status == "en_attente").order_by(Event.start, Event.event_id)
    return [event_out(user, e) for e in db.scalars(q)
            if can_see_event(user, e) and validation.can_validate(user, e)]


@router.get("/{event_id}", response_model=EventOut)
def get_event(event_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> EventOut:
    return event_out(user, get_visible_event(db, user, event_id))


@router.post("", response_model=EventOut, status_code=status.HTTP_201_CREATED)
def create_event(body: EventIn, background: BackgroundTasks, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)) -> EventOut:
    """Central admin -> calendar event (CAL_xxxx) with the status it chooses.
    Bank roles -> declared event (DEC_xxxx) for THEIR bank; status decided by the validation rules.
    The affected forecasts are then re-run automatically (in the background)."""
    start, end = _iso(body.start, "start"), _iso(body.end, "end")
    if end <= start:
        raise _bad("end must be after start")
    channels = _channels(body.channels)
    _check_impact(body.impact)
    ts = to_iso(now())

    if user.role == validation.CENTRAL:
        _check_category(db, body.category, "calendar")
        cal_status = body.status or "confirme"
        if cal_status not in CALENDAR_STATUSES:
            raise _bad("status must be confirme, estime or propose")
        e = Event(event_id=_next_id(db, "CAL"), source="calendar", bank_id=None, status=cal_status,
                  visibility="public", confidence=body.confidence if body.confidence is not None else
                  (1.0 if cal_status == "confirme" else None))
        rule_applied = None
    else:
        if body.status is not None:
            raise HTTPException(status.HTTP_403_FORBIDDEN,
                                detail="status is decided by the validation rules, not by the client")
        if body.visibility not in DECLARED_VISIBILITIES:
            raise _bad(f"visibility must be among {DECLARED_VISIBILITIES}")
        _check_category(db, body.category, "declared")
        d = validation.decide(db, user.role, body.visibility, body.impact)
        e = Event(event_id=_next_id(db, "DEC"), source="declared", bank_id=user.bank_id, status=d.status,
                  visibility=d.visibility, confidence=None)
        if d.status == "approuve":  # auto-approved by the rules
            e.validated_by, e.validated_at = user.user_id, ts
        rule_applied = d.rule_applied

    e.title, e.category, e.start, e.end = body.title.strip(), body.category, start, end
    e.scope, e.channels, e.impact = body.scope or "national", channels, body.impact
    e.description, e.source_comment = body.description, body.source_comment
    e.created_by = e.responsible_user = user.user_id
    e.created_at = e.updated_at = ts
    db.add(e)
    db.flush()
    audit.record(db, entity_type=_entity_type(e), entity_id=e.event_id, action="CREATE", actor_user_id=user.user_id,
                 field_changed=AUDIT_FIELD["status"], old_value=None, new_value=e.status,
                 comment=rule_applied or f"Création ({e.visibility}) : {e.title}")
    if body.assistant_draft:
        audit.record(db, entity_type=_entity_type(e), entity_id=e.event_id, action="ASSISTANT_DRAFT",
                     actor_user_id=user.user_id, comment="Brouillon relu et soumis par l’utilisateur")
    db.commit()
    _refresh(background, db, user, e, "CREATE")
    return event_out(user, e, rule_applied)


@router.patch("/{event_id}", response_model=EventOut)
def patch_event(event_id: str, body: EventPatch, background: BackgroundTasks, db: Session = Depends(get_db),
                user: User = Depends(get_current_user)) -> EventOut:
    """Owner before validation, or central admin. Each changed field -> one audit row."""
    e = get_visible_event(db, user, event_id)
    if not validation.can_edit(user, e):
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="You can't edit this event (validated, or not yours)")

    changes = body.model_dump(exclude_unset=True)
    new: dict[str, object] = {}
    for field, value in changes.items():
        if value is None and field != "confidence":
            continue
        if field in ("start", "end"):
            value = _iso(value, field)
        elif field == "channels":
            value = _channels(value)
        elif field == "impact":
            _check_impact(value)
        elif field == "category":
            _check_category(db, value, e.source)
        elif field == "status":
            if e.source != "calendar":
                raise _bad("the status of a declared event changes only through approve / reject")
            if value not in CALENDAR_STATUSES:
                raise _bad("status must be confirme, estime or propose")
        elif field == "confidence" and e.source != "calendar":
            raise _bad("confidence applies to calendar events only")
        elif isinstance(value, str):
            value = value.strip()
        if getattr(e, field) != value:
            new[field] = value

    if new.get("end", e.end) <= new.get("start", e.start):
        raise _bad("end must be after start")
    if not new:
        return event_out(user, e)

    for field, value in new.items():
        old = getattr(e, field)
        setattr(e, field, value)
        audit.record(db, entity_type=_entity_type(e), entity_id=e.event_id, action=FIELD_ACTION.get(field, "UPDATE"),
                     actor_user_id=user.user_id, field_changed=AUDIT_FIELD.get(field, field),
                     old_value=None if old is None else str(old), new_value=None if value is None else str(value))
    e.updated_at = to_iso(now())
    db.commit()
    _refresh(background, db, user, e, "UPDATE")
    return event_out(user, e)


@router.get("/{event_id}/history", response_model=list[AuditOut])
def event_history(event_id: str, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)) -> list[AuditLog]:
    """Audit trail of one event, oldest first. Anyone who can see the event (404 otherwise)."""
    get_visible_event(db, user, event_id)
    q = select(AuditLog).where(AuditLog.entity_id == event_id).order_by(AuditLog.action_timestamp, AuditLog.audit_id)
    return list(db.scalars(q))


def _validate(db: Session, user: User, event_id: str) -> Event:
    """404 if invisible, 409 if not pending any more, 403 if the user is not its validator."""
    e = get_visible_event(db, user, event_id)
    if e.source != "declared" or e.status != "en_attente":
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Only pending declared events can be reviewed")
    if not validation.can_validate(user, e):
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="You are not a validator for this event")
    return e


def _refresh(background: BackgroundTasks, db: Session, user: User, e: Event, action: str) -> None:
    """After any event change: re-run the forecast of the banks it affects, right after the response
    (so nobody has to press "Générer la prévision"). See forecasting.refresh_after_change."""
    background.add_task(forecasting.refresh_after_change, user.user_id, forecasting.affected_banks(db, e),
                        f"{e.event_id} : {action}")


@router.get("/{event_id}/approval-preview", response_model=ApprovalPreviewOut)
def approval_preview(event_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user),
                     impact: Literal["faible", "moyen", "eleve"] | None = None) -> ApprovalPreviewOut:
    """Forecast with and without approval of this pending declaration."""
    event = _validate(db, user, event_id)
    return ApprovalPreviewOut(**forecasting.preview_approval(db, event, impact=impact))


def calendar_scenario(
    user: User, event: Event, action: str, bank_id: str | None, start: str | None, impact: str | None,
) -> tuple[str, dict | None]:
    """The bank and hypothetical changes allowed by Calendar What-if."""
    shared = event.source == "calendar"
    active = event.status in ("confirme", "estime") if shared else event.status == "approuve"
    allowed = shared and event.status in ("estime", "propose") if action == "confirm" else (
        active and (shared or action != "impact")
    )
    if not allowed:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="This scenario is unavailable for the event")

    if shared:
        if bank_id == "ALL":
            raise _bad("Select one bank for the comparison")
        _, bank_ids = resolve_bank_ids(user, bank_id)
        selected_bank = bank_ids[0]
    else:
        selected_bank, _ = resolve_bank_ids(user, event.bank_id)
        if bank_id is not None and bank_id != selected_bank:
            raise _bad("Use the declaring bank for the comparison")

    changes = None
    if action == "move":
        if not start:
            raise _bad("Choose a new start time")
        new_start = _iso(start, "start")
        duration = parse_iso(event.end) - parse_iso(event.start)
        try:
            new_end = to_iso(parse_iso(new_start) + duration)
        except OverflowError:
            raise _bad("The moved event ends outside supported dates") from None
        changes = {"start": new_start, "end": new_end}
    elif action == "impact":
        _check_impact(impact)
        changes = {"impact": impact}
    elif action == "confirm":
        changes = {"status": "confirme", "confidence": 1.0}
        if impact is not None:
            _check_impact(impact)
            changes["impact"] = impact

    return selected_bank, changes


@router.get("/{event_id}/what-if", response_model=CalendarWhatIfOut)
def calendar_what_if(
    event_id: str, action: Literal["remove", "move", "impact", "confirm"],
    bank_id: str | None = None, start: str | None = None, impact: str | None = None,
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
) -> CalendarWhatIfOut:
    """Compare the live forecast with one hypothetical change to a visible event."""
    event = get_visible_event(db, user, event_id)
    selected_bank, changes = calendar_scenario(user, event, action, bank_id, start, impact)
    return CalendarWhatIfOut(**forecasting.compare_calendar_event(db, event, selected_bank, changes))


def _decide(db: Session, user: User, e: Event, new_status: str, action: str, comment: str | None) -> None:
    ts = to_iso(now())
    old = e.status
    e.status, e.validated_by, e.validated_at, e.updated_at = new_status, user.user_id, ts, ts
    audit.record(db, entity_type=_entity_type(e), entity_id=e.event_id, action=action, actor_user_id=user.user_id,
                 field_changed=AUDIT_FIELD["status"], old_value=old, new_value=new_status, comment=comment)
    db.commit()


@router.post("/{event_id}/approve", response_model=EventOut)
def approve_event(event_id: str, background: BackgroundTasks, body: ApproveIn | None = None,
                  db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> EventOut:
    """A human approves (never automatic). Then the forecast of the event's bank is re-run automatically,
    so the approved event is taken into account (the approval is saved even if the re-run fails)."""
    e = _validate(db, user, event_id)
    comment = (body.comment.strip() if body and body.comment else None) or None
    _decide(db, user, e, "approuve", "APPROVE", comment)
    _refresh(background, db, user, e, "APPROVE")
    return event_out(user, e)


@router.post("/{event_id}/reject", response_model=EventOut)
def reject_event(event_id: str, body: RejectIn, background: BackgroundTasks, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)) -> EventOut:
    """A rejection requires a comment. A rejected event NEVER counts in any forecast
    (the bank's forecast is re-run so it also leaves the "si approuvé" curve)."""
    comment = body.comment.strip()
    if not comment:
        raise _bad("a rejection requires a comment")
    e = _validate(db, user, event_id)
    _decide(db, user, e, "rejete", "REJECT", comment)
    _refresh(background, db, user, e, "REJECT")
    return event_out(user, e)
