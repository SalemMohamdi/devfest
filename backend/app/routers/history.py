"""BE-4 — /api/history (ARCHITECTURE.md §7.2): observed hourly/daily volumes, scoped by scope.py."""
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import case, func, literal, select
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.db import get_db
from backend.app.models import TransactionHourly as Tx
from backend.app.models import User
from backend.app.schemas import HistoryOut, HistoryPoint
from backend.app.scope import resolve_bank_ids
from backend.app.security import get_current_user
from backend.app.timeutil import parse_iso, to_iso

router = APIRouter(tags=["history"])

Channel = Literal["ALL", "TPE", "GAB", "ECOMMERCE", "MOBILE", "GUICHET"]
DEFAULT_DAYS = 14


def _parse(value: str | None, name: str):
    if value is None:
        return None
    try:
        return parse_iso(value)
    except ValueError:
        raise HTTPException(422, detail=f"{name} must be ISO 8601") from None


@router.get("/history", response_model=HistoryOut)
def history(
    bank_id: str | None = Query(None, description="BNK_01..05, or ALL (central admin). Default: own bank / ALL"),
    channel: Channel = "ALL",
    start: str | None = Query(None, description="ISO 8601. Default: end - 14 days"),
    end: str | None = Query(None, description="ISO 8601. Default: AS_OF (demo clock)"),
    freq: Literal["hour", "day"] = "hour",
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> HistoryOut:
    """Sum of tx_count over the selected banks/channels per hour (or day).

    value = null when the bucket contains a feed gap (missing data is never shown as 0).
    Hours before a channel's launch have no rows at all (removed by seed.py), so they never count.
    """
    label, bank_ids = resolve_bank_ids(user, bank_id)  # 403 if out of scope

    end_dt = _parse(end, "end") or parse_iso(settings.as_of)
    start_dt = _parse(start, "start") or end_dt - timedelta(days=DEFAULT_DAYS) + timedelta(hours=1)
    if freq == "day":  # whole days only
        start_dt = start_dt.replace(hour=0, minute=0, second=0)
        end_dt = end_dt.replace(hour=23, minute=0, second=0)
    if start_dt > end_dt:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="start must be before end")

    # Timestamps are stored as fixed-format '+01:00' text, so string order = time order.
    bucket = Tx.ts if freq == "hour" else func.substr(Tx.ts, 1, 10) + literal("T00:00:00+01:00")
    value = case((func.count(Tx.tx_count) < func.count(), None), else_=func.sum(Tx.tx_count))

    q = (
        select(bucket.label("bucket"), value.label("value"))
        .where(Tx.bank_id.in_(bank_ids), Tx.ts >= to_iso(start_dt), Tx.ts <= to_iso(end_dt))
        .group_by("bucket")
        .order_by("bucket")
    )
    if channel != "ALL":
        q = q.where(Tx.channel == channel)

    points = [HistoryPoint(ts=row.bucket, value=row.value) for row in db.execute(q)]
    return HistoryOut(bank_id=label, channel=channel, freq=freq, points=points)
