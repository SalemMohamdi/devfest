"""BE-4 — /api/meta and /api/banks (ARCHITECTURE.md §7.1)."""
from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.codes import CHANNELS
from backend.app.config import settings
from backend.app.db import get_db
from backend.app.models import Bank, EventCategory, User
from backend.app.schemas import BankOut, CategoryOut, MetaOut
from backend.app.scope import allowed_bank_ids
from backend.app.security import get_current_user
from backend.app.timeutil import to_iso
from ml.stage6 import FIRST_REPLAY_ORIGIN

router = APIRouter(tags=["meta"])

STATUSES = {
    "calendar": ["confirme", "estime", "propose"],
    "declared": ["en_attente", "approuve", "rejete"],
    "visibility": ["public", "publie_immediatement", "soumis_validation", "organisation_uniquement"],
    "alert": ["nouvelle", "prise_en_compte", "remplacee"],
}


@router.get("/meta", response_model=MetaOut)
def meta(db: Session = Depends(get_db), _user: User = Depends(get_current_user)) -> MetaOut:
    """Reference lists for filters and forms. Codes only: the UI turns them into French (fr.js)."""
    categories = db.scalars(select(EventCategory).order_by(EventCategory.source, EventCategory.code))
    return MetaOut(
        as_of=to_iso(settings.as_of),
        first_forecast_date=(FIRST_REPLAY_ORIGIN + timedelta(hours=1)).date(),
        channels=CHANNELS,
        categories=[CategoryOut.model_validate(c) for c in categories],
        statuses=STATUSES,
        impacts=["faible", "moyen", "eleve"],
        horizons=["1h", "24h", "168h"],
    )


@router.get("/banks", response_model=list[BankOut])
def banks(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> list[BankOut]:
    """Only the banks the user may see (central admin: 5, bank roles: their own)."""
    rows = db.scalars(select(Bank).where(Bank.bank_id.in_(allowed_bank_ids(user))).order_by(Bank.bank_id))
    return [
        BankOut(
            bank_id=b.bank_id,
            name=b.name,
            capacity_tx_per_hour=b.capacity_tx_per_hour,
            launches={ch: to_iso(b.launch(ch)) for ch in CHANNELS},
        )
        for b in rows
    ]
