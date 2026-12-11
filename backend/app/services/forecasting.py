"""Forecast runs: compute, store, read back (BE-5). ARCHITECTURE.md §3, §7.2.

Active forecasts use the saved Stage 6 CatBoost checkpoints.

Storage: one ForecastRun row + one ForecastPoint per (bank, channel, lead). Totals (channel=ALL, bank=ALL)
are sums computed when reading.
"""
import logging
import threading
from datetime import date, datetime, time, timedelta

from fastapi import HTTPException, status
from sqlalchemy import and_, func, insert, or_, select
from sqlalchemy.orm import Session

from backend.app.codes import CHANNELS
from backend.app.config import settings
from backend.app.models import (AlertRule, AuditLog, Bank, Event, ForecastExplanation, ForecastPoint, ForecastRun,
                                TransactionHourly as Tx, User)
from backend.app.services import audit, stage6
from backend.app.timeutil import ALGIERS, now, parse_iso, to_iso
from ml.stage6 import (FIRST_REPLAY_ORIGIN, FORECAST_HOURS, LATEST_FORECAST_ORIGIN, MODEL_VERSION,
                       RELEASE_ORIGIN, Stage6Unavailable)

log = logging.getLogger(__name__)

HORIZON = FORECAST_HOURS


# ---------------------------------------------------------------- helpers
def _h(dt: datetime, hours: int) -> str:
    return to_iso(dt + timedelta(hours=hours))


def check_as_of(value: str | None, *, start_date: date | None = None, start_hour: int | None = None) -> datetime:
    """Resolve the hour before the requested window in Africa/Algiers."""
    if start_date is None and start_hour is not None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="start_hour requires start_date.")
    if start_date is not None and value is not None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Use either as_of or start_date.")
    if start_date is None:
        dt = parse_iso(value or settings.as_of).replace(minute=0, second=0, microsecond=0)
    else:
        dt = datetime.combine(start_date, time(start_hour or 0), tzinfo=ALGIERS) - timedelta(hours=1)
    cutoff = min(parse_iso(settings.as_of), RELEASE_ORIGIN)
    if dt > cutoff and (start_date is None or cutoff < RELEASE_ORIGIN):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="as_of is after the end of the data (AS_OF)")
    if dt < FIRST_REPLAY_ORIGIN:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail=f"CatBoost replay is available from {to_iso(FIRST_REPLAY_ORIGIN)}.")
    if dt > LATEST_FORECAST_ORIGIN:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="The forecast start is out of range.")
    return dt


def peak_rule(rules: list[AlertRule], bank_id: str | None, channel: str | None) -> AlertRule:
    """Most specific rule wins: (bank, channel) > (bank, any) > (any, channel) > default."""
    for b, c in ((bank_id, channel), (bank_id, None), (None, channel), (None, None)):
        for r in rules:
            if r.bank_id == b and r.channel == c:
                return r
    return AlertRule(pct_increase=30.0, min_volume=100.0, abs_threshold=None, capacity_pct=85.0)


def is_peak(yhat: float | None, normal: float | None, rule: AlertRule, margin: float = 1.0) -> bool:
    """ARCHITECTURE.md §3.8: yhat >= N*(1+pct)*margin and yhat >= min_volume, or yhat >= abs_threshold.

    Optional margins support alert benchmarks. Live CatBoost runs use the configured thresholds."""
    if yhat is None:
        return False
    if rule.abs_threshold is not None and yhat >= rule.abs_threshold:
        return True
    return (normal is not None and yhat >= normal * (1 + rule.pct_increase / 100) * margin
            and yhat >= rule.min_volume)


def _counting_events(db: Session, bank_id: str) -> list[Event]:
    """Events that count in bank X's main forecast (CLAUDE.md §7.8): calendar confirme/estime,
    declared approuve OF THAT BANK only. Never rejete, never another bank's declared event."""
    return list(db.scalars(select(Event).where(or_(
        and_(Event.source == "calendar", Event.status.in_(["confirme", "estime"])),
        and_(Event.source == "declared", Event.status == "approuve", Event.bank_id == bank_id),
    ))))


def _num(value) -> float | None:
    import pandas as pd

    return None if pd.isna(value) else float(value)


def _catboost_forecast(db: Session, banks: list[Bank], as_of: datetime,
                       rules: list[AlertRule]) -> tuple[list[dict], list[dict]]:
    points, explanations = [], []
    try:
        for bank in banks:
            frame, effects = stage6.forecast(db, bank, as_of)
            for row in frame.to_dict("records"):
                rule = peak_rule(rules, bank.bank_id, row["channel"])
                normal = _num(row["normal"])
                points.append({
                    "bank_id": bank.bank_id, "channel": row["channel"], "ts": to_iso(row["ts"]),
                    "lead": int(row["lead"]), "yhat": float(row["yhat"]), "lo": float(row["lo"]),
                    "hi": float(row["hi"]), "baseline": _num(row["baseline"]), "normal": normal,
                    "is_peak": is_peak(row["yhat"], normal, rule), "scenario_yhat": _num(row["scenario_yhat"]),
                })
            explanations.extend({
                **effect, "bank_id": bank.bank_id,
                "start": to_iso(effect["start"]), "end": to_iso(effect["end"]),
            } for effect in effects)
    except (Stage6Unavailable, OSError) as exc:
        log.exception("Stage 6 CatBoost forecast is unavailable")
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="Stage 6 CatBoost forecasts are unavailable.") from exc
    return points, explanations


# ---------------------------------------------------------------- runs
def _next_run_id(db: Session) -> str:
    last = db.scalar(select(func.max(ForecastRun.run_id)))
    n = int(last.split("_")[1]) + 1 if last else 1
    return f"RUN_{n:04d}"


def _event_revisions(db: Session, bank_ids: list[str]) -> dict[str, str]:
    """Latest shared calendar or own-bank event audit entry for each bank."""
    calendar = db.scalar(select(func.max(AuditLog.audit_id)).where(AuditLog.entity_type == "calendar_event")) or ""
    declarations = dict(db.execute(
        select(Event.bank_id, func.max(AuditLog.audit_id)).join(AuditLog, AuditLog.entity_id == Event.event_id)
        .where(AuditLog.entity_type == "declared_event", Event.bank_id.in_(bank_ids))
        .group_by(Event.bank_id)
    ).all())
    return {bank: max(calendar, declarations.get(bank, "")) for bank in bank_ids}


# One run is created at a time. Without this, two requests arriving together (the dashboard asks for
# /forecasts and /forecasts/summary at once) both pick the same next RUN_xxxx id and the 2nd one fails.
# The API runs as one process on SQLite, so a lock inside the process is enough. RLock: ensure_runs
# holds it while calling create_run.
_RUN_LOCK = threading.RLock()


def create_run(db: Session, user: User, bank_ids: list[str], as_of: datetime) -> ForecastRun:
    with _RUN_LOCK:
        for _ in range(2):
            run = _create_run(db, user, bank_ids, as_of)
            if run is not None:
                return run
    raise HTTPException(status.HTTP_409_CONFLICT, detail="Events changed during forecasting. Retry the request.")


def _create_run(db: Session, user: User, bank_ids: list[str], as_of: datetime) -> ForecastRun | None:
    """Compute + store a run for these banks, generate its alerts, audit it, commit. Returns the run.
    Alerts only for runs at the demo clock (AS_OF): a replay run looks at the past and must not
    replace today's alerts. The new alerts are in `run.alerts_created` (list of Alert)."""
    from backend.app.services import alerts  # here, not at the top: alerts.py imports this module

    banks = list(db.scalars(select(Bank).where(Bank.bank_id.in_(bank_ids)).order_by(Bank.bank_id)))
    rules = list(db.scalars(select(AlertRule)))

    revisions = _event_revisions(db, bank_ids) if as_of >= RELEASE_ORIGIN else None
    points, explanations = _catboost_forecast(db, banks, as_of, rules)

    run = ForecastRun(run_id=_next_run_id(db), as_of=to_iso(as_of), created_at=to_iso(now()),
                      created_by=user.user_id, bank_ids=",".join(bank_ids), model_version=MODEL_VERSION, scenario=False)
    db.add(run)
    db.flush()
    # Once SQLite grants the write lock, catch event edits committed while inference was running.
    if revisions is not None and revisions != _event_revisions(db, bank_ids):
        db.rollback()
        return None
    if points:
        db.execute(insert(ForecastPoint), [{**p, "run_id": run.run_id} for p in points])
    if explanations:
        db.execute(insert(ForecastExplanation), [{**x, "run_id": run.run_id} for x in explanations])
    is_now = as_of == parse_iso(settings.as_of)
    run.alerts_created = alerts.generate_for_run(db, run) if is_now else []
    audit.record(db, entity_type="forecast", entity_id=run.run_id, action="FORECAST_RUN", actor_user_id=user.user_id,
                 comment=f"as_of={run.as_of} banks={run.bank_ids} model={run.model_version} points={len(points)} "
                         f"explanations={len(explanations)} "
                         f"alerts={len(run.alerts_created)}")
    db.commit()
    return run


def latest_runs(db: Session, bank_ids: list[str], as_of: datetime) -> dict[str, str]:
    """Newest stored CatBoost run for each bank at this origin."""
    rows = db.execute(
        select(ForecastPoint.bank_id, func.max(ForecastPoint.run_id))
        .join(ForecastRun, ForecastRun.run_id == ForecastPoint.run_id)
        .where(ForecastRun.as_of == to_iso(as_of), ForecastRun.scenario.is_(False),
               ForecastRun.model_version == MODEL_VERSION, ForecastPoint.bank_id.in_(bank_ids))
        .group_by(ForecastPoint.bank_id)
    )
    runs = dict(rows.all())
    if not runs or as_of < RELEASE_ORIGIN:
        return runs
    revisions = _event_revisions(db, bank_ids)
    run_audit = dict(db.execute(
        select(AuditLog.entity_id, func.max(AuditLog.audit_id))
        .where(AuditLog.entity_type == "forecast", AuditLog.action == "FORECAST_RUN",
               AuditLog.entity_id.in_(set(runs.values())))
        .group_by(AuditLog.entity_id)
    ).all())
    return {bank: run for bank, run in runs.items() if run_audit.get(run, "") > revisions[bank]}


def ensure_runs(db: Session, user: User, bank_ids: list[str], as_of: datetime) -> dict[str, str]:
    """Latest run per bank; banks with no run yet at this as_of get one now (so the dashboard never starts empty)."""
    runs = latest_runs(db, bank_ids, as_of)
    if all(b in runs for b in bank_ids):
        return runs
    with _RUN_LOCK:
        db.expire_all()  # another request may have created the run while we waited for the lock
        runs = latest_runs(db, bank_ids, as_of)
        missing = [b for b in bank_ids if b not in runs]
        if missing:
            create_run(db, user, missing, as_of)
            runs = latest_runs(db, bank_ids, as_of)
            if any(b not in runs for b in bank_ids):
                raise HTTPException(status.HTTP_409_CONFLICT, detail="Events changed during forecasting. Retry the request.")
    return runs


def observed(db: Session, bank_ids: list[str], channel: str, start: str, end: str) -> dict[str, float | None]:
    """{ts: observed total} for replay mode. null when the hour has a feed gap."""
    value = func.iif(func.count(Tx.tx_count) < func.count(), None, func.sum(Tx.tx_count))
    q = select(Tx.ts, value).where(Tx.bank_id.in_(bank_ids), Tx.ts >= start, Tx.ts <= end).group_by(Tx.ts)
    if channel != "ALL":
        q = q.where(Tx.channel == channel)
    return dict(db.execute(q).all())


def read_explanations(db: Session, runs: dict[str, str]) -> list[dict]:
    """Stored event effects of these runs (one bank per run). Each item says which bank it belongs to."""
    if not runs:
        return []
    rows = db.scalars(select(ForecastExplanation).where(
        or_(*[and_(ForecastExplanation.bank_id == b, ForecastExplanation.run_id == r) for b, r in runs.items()])
    ).order_by(ForecastExplanation.start, ForecastExplanation.bank_id, ForecastExplanation.event_id))
    return [{
        "event_id": x.event_id, "bank_id": x.bank_id, "title": x.title, "status": x.status,
        "effect_pct": round(x.effect_pct, 1),
        "effect_lo_pct": None if x.effect_lo_pct is None else round(x.effect_lo_pct, 1),
        "effect_hi_pct": None if x.effect_hi_pct is None else round(x.effect_hi_pct, 1),
        "start": x.start, "end": x.end, "note": "Effet estimé, pas une certitude",
    } for x in rows]


def read_points(db: Session, runs: dict[str, str], channel: str, horizon: int, bank_label: str,
                as_of: datetime, scenario: bool = True) -> list[dict]:
    """Sum the stored points over the selected banks/channels, per hour, up to `horizon` hours ahead.
    scenario=False leaves out the "si approuvé" curve (scenario_yhat = null)."""
    if not runs:
        return []
    q = (
        select(ForecastPoint.ts, ForecastPoint.lead,
               func.sum(ForecastPoint.yhat), func.sum(ForecastPoint.lo), func.sum(ForecastPoint.hi),
               func.sum(ForecastPoint.baseline), func.sum(ForecastPoint.normal),
               # scenario of a total: series without pending events count with their normal forecast;
               # null when no series of the total has a scenario at all
               func.iif(func.count(ForecastPoint.scenario_yhat) > 0,
                        func.sum(func.coalesce(ForecastPoint.scenario_yhat, ForecastPoint.yhat)), None))
        .where(or_(*[and_(ForecastPoint.bank_id == b, ForecastPoint.run_id == r) for b, r in runs.items()]),
               ForecastPoint.lead <= horizon)
        .group_by(ForecastPoint.ts, ForecastPoint.lead)
        .order_by(ForecastPoint.lead)
    )
    if channel != "ALL":
        q = q.where(ForecastPoint.channel == channel)

    rules = list(db.scalars(select(AlertRule)))
    rule = peak_rule(rules, None if bank_label == "ALL" else bank_label, None if channel == "ALL" else channel)

    replay = as_of < parse_iso(settings.as_of)
    obs = observed(db, list(runs), channel, _h(as_of, 1), _h(as_of, horizon)) if replay else {}

    out = []
    for ts, lead, yhat, lo, hi, baseline, normal, scen in db.execute(q):
        out.append({
            "ts": ts, "lead": lead, "yhat": round(yhat, 1), "lo": round(lo, 1), "hi": round(hi, 1),
            "baseline": None if baseline is None else round(baseline, 1),
            "normal": None if normal is None else round(normal, 1),
            "observed": obs.get(ts),
            "is_peak": is_peak(yhat, normal, rule),
            "scenario_yhat": None if scen is None or not scenario else round(scen, 1),
        })
    return out
