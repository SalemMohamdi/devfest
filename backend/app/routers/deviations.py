"""Pics inexpliqués — GET /api/deviations, POST /api/deviations/{id}/dismiss (ARCHITECTURE.md §7.4b).
Reality vs last week's forecast, per bank x channel (services/deviations.py). Scoped by scope.py (403 outside).
A person decides what to do: declare the cause (normal POST /events) or dismiss it with a comment (audited).
"""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.db import get_db
from backend.app.models import DeviationReview, ForecastRun, User
from backend.app.schemas import DeviationOut, DeviationsOut, DismissIn
from backend.app.scope import resolve_bank_ids
from backend.app.security import get_current_user
from backend.app.services import audit
from backend.app.services import deviations as dv
from backend.app.services import forecasting as fc
from backend.app.timeutil import now, to_iso

router = APIRouter(prefix="/deviations", tags=["deviations"])


def _compute(db: Session, user: User, bank_ids: list[str]):
    as_of = fc.check_as_of(None)
    origin = dv.window_origin(as_of)
    runs = fc.ensure_runs(db, user, bank_ids, origin)
    items = dv.for_banks(db, runs, as_of)
    model = db.get(ForecastRun, max(runs.values())).model_version if runs else fc.BASELINE_MODEL
    return as_of, origin, model, items


@router.get("", response_model=DeviationsOut)
def list_deviations(
    bank_id: str | None = Query(None, description="BNK_01..05, or ALL (central admin). Default: your scope"),
    status_: Literal["a_traiter", "explique", "ignore"] | None = Query(None, alias="status"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> DeviationsOut:
    """Unexplained deviations of the last 7 days (observed vs the forecast made 7 days ago)."""
    _, bank_ids = resolve_bank_ids(user, bank_id)
    as_of, origin, model, items = _compute(db, user, bank_ids)
    counts = {b: {"a_traiter": 0, "explique": 0, "ignore": 0} for b in bank_ids}
    for i in items:
        counts[i["bank_id"]][i["status"]] += 1
    return DeviationsOut(
        window_start=to_iso(origin), window_end=to_iso(as_of), model=model,
        spike_factor=dv.SPIKE_FACTOR, drop_factor=dv.DROP_FACTOR, min_volume=dv.min_volume(db), counts=counts,
        items=[i for i in items if status_ is None or i["status"] == status_],
    )


@router.post("/{deviation_id}/dismiss", response_model=DeviationOut)
def dismiss(deviation_id: str, body: DismissIn, db: Session = Depends(get_db),
            user: User = Depends(get_current_user)) -> DeviationOut:
    """A person decides the deviation needs no event (e.g. known one-off). Comment required, audited, final."""
    bank = deviation_id[4:10] if deviation_id.startswith("DEV_") else ""
    resolve_bank_ids(user, bank)  # 403 outside the user's scope
    _, _, _, items = _compute(db, user, [bank])
    item = next((i for i in items if i["deviation_id"] == deviation_id), None)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Deviation not found")
    if item["status"] != "a_traiter":
        raise HTTPException(status.HTTP_409_CONFLICT, detail=f"Deviation already {item['status']}")
    ts = to_iso(now())
    comment = body.comment.strip()
    db.add(DeviationReview(deviation_id=deviation_id, bank_id=bank, action="ignore", comment=comment,
                           actor_user_id=user.user_id, reviewed_at=ts))
    audit.record(db, entity_type="deviation", entity_id=deviation_id, action="DISMISS",
                 actor_user_id=user.user_id, field_changed="status", old_value="a_traiter", new_value="ignore",
                 comment=comment)
    db.commit()
    item.update(status="ignore", review={"actor_user_id": user.user_id, "reviewed_at": ts, "comment": comment})
    return DeviationOut(**item)
