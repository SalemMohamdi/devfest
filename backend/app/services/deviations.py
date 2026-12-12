"""Pics inexpliqués: hours where reality left the forecast's 80 % range by a lot, with no known event behind them.

After the fact, never before: we compare last week's observed volumes with the forecast made at the start of that
week (origin = demo clock - 7 days, the same replay week as the Model page), per bank x channel.

An hour is flagged when it is outside the 80 % range AND far from the forecast:
- spike ("hausse"): observed > hi and observed >= SPIKE_FACTOR x forecast, observed >= min_volume;
- drop ("baisse"): observed < lo and observed <= DROP_FACTOR x forecast, forecast >= min_volume.
The factors come from the student pack's labels (peak_labels_train.csv): the 4 `pic_inexpliqué` average x2.5 the
usual volume and the 5 `incident_baisse` x0.18, so x1.8 / x0.5 catch that size while ignoring the ~19 % of hours
that are simply outside an 80 % range. min_volume is the default alert rule's, so night-time noise is left out.

Flagged hours of one bank x channel x direction are grouped like alerts (a 1-2 h dip does not split a period).
Each period is then:
- "explique": an event the bank may see (scope.bank_can_see_event) overlaps it on that channel,
- "ignore": a person dismissed it with a comment (DeviationReview, audited),
- "a_traiter": otherwise -> the bank is asked to declare the cause, or to dismiss it.
Nothing here writes: the routes do (dismiss) or the normal POST /events does (declare the cause).
"""
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import AlertRule, DeviationReview, Event, ForecastPoint, TransactionHourly
from backend.app.scope import bank_can_see_event
from backend.app.services.alerts import _groups
from backend.app.timeutil import to_iso

SPIKE_FACTOR = 1.8
DROP_FACTOR = 0.5
WINDOW_DAYS = 7


def window_origin(as_of):
    """The forecast compared with reality: the one made at the start of the last 7 days."""
    return as_of - timedelta(days=WINDOW_DAYS)


def min_volume(db: Session) -> float:
    rule = db.scalar(select(AlertRule).where(AlertRule.bank_id.is_(None), AlertRule.channel.is_(None)))
    return float(rule.min_volume) if rule and rule.min_volume is not None else 100.0


def direction_of(p: dict, min_vol: float) -> str | None:
    o, y = p["observed"], p["yhat"]
    if o is None:
        return None  # feed gap: unknown, never a deviation
    if o > p["hi"] and o >= SPIKE_FACTOR * y and o >= min_vol:
        return "hausse"
    if o < p["lo"] and o <= DROP_FACTOR * y and y >= min_vol:
        return "baisse"
    return None


def deviation_id(bank_id: str, channel: str, start: str, direction: str) -> str:
    """Stable id from the period itself: DEV_BNK_01_GAB_2026102606_H (H = hausse, B = baisse)."""
    return f"DEV_{bank_id}_{channel}_{start[:13].replace('-', '').replace('T', '')}_{direction[0].upper()}"


def find(points: list[dict], bank_id: str, events: list[Event], min_vol: float) -> list[dict]:
    """Pure part: periods of one bank from its points (channel, ts, lead, yhat, lo, hi, observed)."""
    out = []
    by_series: dict[tuple, list[dict]] = {}
    for p in sorted(points, key=lambda p: p["lead"]):
        d = direction_of(p, min_vol)
        if d:
            by_series.setdefault((p["channel"], d), []).append(p)
    for (channel, d), flagged in sorted(by_series.items()):
        for g in _groups(flagged):
            worst = max(g, key=lambda p: abs(p["observed"] - p["yhat"]))
            start, end = g[0]["ts"], g[-1]["ts"]
            linked = [e for e in events if bank_can_see_event(bank_id, e) and channel in e.channel_list
                      and e.start <= end and e.end >= start]
            out.append({
                "deviation_id": deviation_id(bank_id, channel, start, d),
                "bank_id": bank_id, "channel": channel, "direction": d,
                "start": start, "end": end, "hours": len(g),
                "peak_ts": worst["ts"], "observed": round(worst["observed"], 1), "yhat": round(worst["yhat"], 1),
                "lo": round(worst["lo"], 1), "hi": round(worst["hi"], 1),
                "ratio": round(worst["observed"] / worst["yhat"], 2) if worst["yhat"] else None,
                "gap_volume": round(sum(p["observed"] - p["yhat"] for p in g), 1),
                "linked_event_ids": [e.event_id for e in linked],
                "linked_events": [{"event_id": e.event_id, "title": e.title, "status": e.status} for e in linked],
            })
    return out


def for_banks(db: Session, runs: dict[str, str], as_of) -> list[dict]:
    """All periods of these banks' replay runs, with their status (a_traiter / explique / ignore)."""
    events = list(db.scalars(select(Event)))
    reviews = {r.deviation_id: r for r in db.scalars(select(DeviationReview).where(DeviationReview.bank_id.in_(runs)))}
    min_vol = min_volume(db)
    items = []
    for bank_id, run_id in sorted(runs.items()):
        points = [dict(r._mapping) for r in db.execute(
            select(ForecastPoint.channel, ForecastPoint.ts, ForecastPoint.lead, ForecastPoint.yhat, ForecastPoint.lo,
                   ForecastPoint.hi).where(ForecastPoint.run_id == run_id, ForecastPoint.bank_id == bank_id))]
        for item in find_observed(db, points, bank_id, as_of, events, min_vol):
            review = reviews.get(item["deviation_id"])
            item["status"] = "ignore" if review else ("explique" if item["linked_event_ids"] else "a_traiter")
            item["review"] = ({"actor_user_id": review.actor_user_id, "reviewed_at": review.reviewed_at,
                               "comment": review.comment} if review else None)
            items.append(item)
    order = {"a_traiter": 0, "explique": 1, "ignore": 2}
    return sorted(items, key=lambda i: (order[i["status"]], i["start"]), reverse=False)


def find_observed(db: Session, points: list[dict], bank_id: str, as_of, events: list[Event],
                  min_vol: float) -> list[dict]:
    """Compare raw forecast points with observed hours, for either saved or in-memory runs."""
    if not points:
        return []
    first, end = min(p["ts"] for p in points), to_iso(as_of)
    observed = {(r.channel, r.ts): r.tx_count for r in db.execute(
        select(TransactionHourly.channel, TransactionHourly.ts, TransactionHourly.tx_count)
        .where(TransactionHourly.bank_id == bank_id, TransactionHourly.ts >= first, TransactionHourly.ts <= end))}
    return find(
        [{**p, "observed": observed.get((p["channel"], p["ts"]))} for p in points if p["ts"] <= end],
        bank_id, events, min_vol,
    )
