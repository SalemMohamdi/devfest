"""Smart Window Advisor: the lowest-risk time slots for a movable bank event (decision support, never a decision).

A bank planning a maintenance window or a campaign asks: "when, in the next 7 days, does this hurt least?".
We scan every possible start in the +168 h forecast of THAT bank (the run already served to it, so the same
model, ranges and event effects the dashboard shows) and rank the slots:

- "reduction" events (maintenance: the measured effect table gives ~x0.31, volume drops): the risk is the
  number of transactions exposed to the interruption -> minimise the forecast volume of the concerned
  channels over the slot (sum of yhat);
- "addition" events (campaigns, promotions: volume rises): the risk is a higher volume peak -> minimise the
  projected peak of the bank, prudent case = upper end of the 80 % range (P90) with the category's measured
  effect applied to the concerned channels, shown as a ratio to the nominal capacity (CLAUDE.md §7.1).

Returns the 3 best non-overlapping slots and, when the user already chose one inside the horizon, how much
each suggestion changes it. The user keeps the choice: the form only pre-fills the dates (CLAUDE.md §7.3).
Scope: the caller resolves the bank through scope.py; this module only reads that bank's run.
"""
import json
import logging
from datetime import datetime
from functools import cache

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import ROOT
from backend.app.models import Bank, ForecastPoint
from backend.app.timeutil import parse_iso

log = logging.getLogger(__name__)

UPLIFT_FILE = ROOT / "ml" / "artifacts" / "uplift.json"  # M1's measured effect per declared category
TOP_N = 3


@cache
def _factors() -> dict[str, dict]:
    try:
        return json.loads(UPLIFT_FILE.read_text(encoding="utf-8"))["by_type"]
    except (OSError, KeyError, ValueError):
        log.warning("uplift.json unavailable: the advisor uses no category effect")
        return {}


def category_effect(category: str) -> tuple[float, float | None, float | None]:
    """(factor, q25, q75) measured on history for this category; 1.0 when unknown."""
    row = _factors().get(category) or {}
    return float(row.get("factor", 1.0)), row.get("q25"), row.get("q75")


def _series(db: Session, run_id: str, bank_id: str, channels: list[str]) -> list[dict]:
    """One row per forecast hour: concerned channels (yhat, hi, peak flag) and the bank total (hi)."""
    rows: dict[str, dict] = {}
    for ts, lead, channel, yhat, hi, peak in db.execute(
            select(ForecastPoint.ts, ForecastPoint.lead, ForecastPoint.channel, ForecastPoint.yhat,
                   ForecastPoint.hi, ForecastPoint.is_peak)
            .where(ForecastPoint.run_id == run_id, ForecastPoint.bank_id == bank_id)):
        r = rows.setdefault(ts, {"ts": ts, "lead": lead, "yhat": 0.0, "hi": 0.0, "total_hi": 0.0, "peak": False})
        r["total_hi"] += hi
        if channel in channels:
            r["yhat"] += yhat
            r["hi"] += hi
            r["peak"] = r["peak"] or bool(peak)
    return sorted(rows.values(), key=lambda r: r["lead"])


def _score(hours: list[dict], i: int, n: int, factor: float, capacity: int) -> dict:
    window = hours[i:i + n]
    projected = [h["total_hi"] - h["hi"] + h["hi"] * factor for h in window]  # prudent bank peak with the event
    peak = max(projected)
    return {
        "start": window[0]["ts"],
        "end": window[-1]["ts"],
        "volume": round(sum(h["yhat"] for h in window), 1),
        "peak_channels": round(max(h["yhat"] for h in window), 1),
        "projected_peak": round(peak, 1),
        "capacity_pct": round(100 * peak / capacity, 1) if capacity else None,
        "peak_hours": sum(h["peak"] for h in window),
    }


def _key(mode: str):
    if mode == "reduction":  # fewest transactions exposed, then the lowest peak
        return lambda w: (w["volume"], w["projected_peak"])
    return lambda w: (w["projected_peak"], w["volume"])


def advise(db: Session, bank_id: str, run_id: str, *, category: str, channels: list[str], duration_hours: int,
           requested_start: datetime | None = None) -> dict:
    factor, q25, q75 = category_effect(category)
    mode = "reduction" if factor < 1 else "addition"
    capacity = db.scalar(select(Bank.capacity_tx_per_hour).where(Bank.bank_id == bank_id))
    hours = _series(db, run_id, bank_id, channels)
    n = duration_hours
    out = {"mode": mode, "factor": round(factor, 3), "factor_lo": q25, "factor_hi": q75,
           "capacity_tx_per_hour": capacity, "horizon_start": hours[0]["ts"] if hours else None,
           "horizon_end": hours[-1]["ts"] if hours else None, "requested": None, "windows": []}
    if len(hours) < n:
        return out

    candidates = [_score(hours, i, n, factor, capacity) for i in range(len(hours) - n + 1)]
    requested = None
    if requested_start is not None:
        index = {h["ts"]: i for i, h in enumerate(hours)}
        start = requested_start.replace(minute=0, second=0, microsecond=0)
        i = next((k for ts, k in index.items() if parse_iso(ts) == start), None)
        if i is not None and i + n <= len(hours):
            requested = candidates[i]
    out["requested"] = requested

    chosen: list[tuple[int, dict]] = []
    for i, w in sorted(enumerate(candidates), key=lambda x: _key(mode)(x[1])):
        if all(abs(i - j) >= n for j, _ in chosen):  # non-overlapping suggestions
            chosen.append((i, w))
        if len(chosen) == TOP_N:
            break
    metric = "volume" if mode == "reduction" else "projected_peak"
    for rank, (_, w) in enumerate(chosen, start=1):
        w = dict(w, rank=rank, is_requested=bool(requested and w["start"] == requested["start"]))
        if requested and requested[metric]:
            w["change_pct"] = round(100 * (w[metric] / requested[metric] - 1), 1)
            if w["capacity_pct"] is not None and requested["capacity_pct"] is not None:
                w["capacity_points"] = round(w["capacity_pct"] - requested["capacity_pct"], 1)
        out["windows"].append(w)
    return out
