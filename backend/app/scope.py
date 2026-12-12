"""Bank isolation — the ONLY place where "who may see what" is decided (CLAUDE.md §7.5, ARCHITECTURE.md §5.2).

- allowed_bank_ids(user): central admin -> all banks; bank roles -> [own bank].
- resolve_bank_ids(user, bank_id): turns a `?bank_id=` query param into the list of banks to read, 403 if out of scope.
- can_see_event(user, event): visibility of one calendar/declared event. Invisible -> the route answers 404.

Never hide things only in the frontend: every route must go through these functions.
"""
from functools import lru_cache

from fastapi import HTTPException, status
from sqlalchemy import select

from backend.app.db import SessionLocal
from backend.app.models import Bank, Event, User

CENTRAL_ADMIN = "central_admin"
CONSOLIDATED = "ALL"  # bank_id value meaning "sum of all banks" (central admin only)


@lru_cache
def _all_bank_ids() -> tuple[str, ...]:
    """Bank ids are reference data (seeded once, never edited at runtime), so we read them once."""
    with SessionLocal() as db:
        return tuple(db.scalars(select(Bank.bank_id).order_by(Bank.bank_id)))


def allowed_bank_ids(user: User) -> list[str]:
    if user.role == CENTRAL_ADMIN:
        return list(_all_bank_ids())
    return [user.bank_id] if user.bank_id else []


def resolve_bank_ids(user: User, bank_id: str | None) -> tuple[str, list[str]]:
    """Return (label, bank_ids) for a data query.

    - bank_id None    -> central admin: consolidated ("ALL", all banks); bank roles: their own bank.
    - bank_id "ALL"   -> consolidated total, central admin only.
    - bank_id "BNK_x" -> that bank, if allowed. Otherwise 403.
    """
    allowed = allowed_bank_ids(user)
    if bank_id is None:
        if user.role == CENTRAL_ADMIN:
            return CONSOLIDATED, allowed
        return allowed[0], allowed
    if bank_id == CONSOLIDATED:
        if user.role != CENTRAL_ADMIN:
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Consolidated total is for the central admin only")
        return CONSOLIDATED, allowed
    if bank_id not in allowed:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="bank_id outside your scope")
    return bank_id, [bank_id]


def bank_can_see_event(bank_id: str, event: Event) -> bool:
    """Same rule as can_see_event, for what a bank's own users may see (used when the server works for a bank,
    e.g. which events may explain that bank's deviations). Rejected events never explain anything."""
    if event.status == "rejete":
        return False
    if event.source == "calendar" or event.bank_id == bank_id:
        return True
    return event.status == "approuve" and event.visibility != "organisation_uniquement"


def can_see_event(user: User, event: Event) -> bool:
    """ARCHITECTURE.md §3.6 table + §5.1.

    - calendar events (CAL_xxxx): everyone, whatever the status.
    - central admin: every declared event (org-only ones are shown as "confidentiel" by the UI).
    - own bank's declared events: all of them (any status, any visibility).
    - another bank's declared event: only if `approuve` AND not `organisation_uniquement`.
      (`en_attente` -> declaring bank + validators; `rejete` -> declaring bank only.)
    """
    if event.source == "calendar":
        return True
    if user.role == CENTRAL_ADMIN:
        return True
    if event.bank_id == user.bank_id:
        return True
    return event.status == "approuve" and event.visibility != "organisation_uniquement"
