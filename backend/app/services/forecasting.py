"""Forecast runs: compute, store, read back (BE-5). ARCHITECTURE.md §3, §7.2.

Model choice (FORECAST_MODEL in .env, switch any time and restart the API):
- catboost -> the team's CatBoost ensemble (ml_catboost/, via services/catboost_forecast.py) for the live demo
  clock. When it can't answer (replay date, missing file, error) the run falls back to LightGBM below.
- lightgbm -> M1's LightGBM model through `ml.predict.forecast` (M1 contract, docs/team/PLAN.md §2).
- baseline, or if the ML call fails -> the built-in seasonal-naive baseline below. This is the
  required safe fallback (CLAUDE.md §12), so the demo always has a forecast.
The model that really ran is stored on each run (model_version) and shown in the UI.

Storage: one ForecastRun row + one ForecastPoint per (bank, channel, lead). Totals (channel=ALL, bank=ALL)
are sums computed when reading.
"""
import logging
import threading
from datetime import datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import and_, func, insert, or_, select
from sqlalchemy.orm import Session

from backend.app.codes import CHANNELS
from backend.app.config import settings
from backend.app.models import (AlertRule, AuditLog, Bank, Event, ForecastExplanation, ForecastPoint, ForecastRun,
                                TransactionHourly as Tx, User)
from backend.app.services import audit
from backend.app.timeutil import now, parse_iso, to_iso

log = logging.getLogger(__name__)

HORIZON = 168  # hours forecast per run
WEEK = 168
BAND_PCT = 0.15  # baseline band = ±15 % (ML-2 stub rule) until the residual-quantile bands arrive (ML-5)
BASELINE_MODEL = "baseline_seasonal_naive"


# ---------------------------------------------------------------- helpers
def _h(dt: datetime, hours: int) -> str:
    return to_iso(dt + timedelta(hours=hours))


def check_as_of(value: str | None) -> datetime:
    """Demo clock by default. Earlier = replay mode. Rounded down to the hour. 400 if no usable history."""
    dt = parse_iso(value) if value else parse_iso(settings.as_of)
    dt = dt.replace(minute=0, second=0, microsecond=0)
    if dt > parse_iso(settings.as_of):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="as_of is after the end of the data (AS_OF)")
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

    margin < 1 only on hours forecast by LightGBM: the model stays below the truth on peak hours, so ML-11
    calibrated on June the forecast level that best announces a real +30 % peak (see `peak_margins`)."""
    if yhat is None:
        return False
    if rule.abs_threshold is not None and yhat >= rule.abs_threshold:
        return True
    return (normal is not None and yhat >= normal * (1 + rule.pct_increase / 100) * margin
            and yhat >= rule.min_volume)


def peak_margins(model_version: str | None, as_of: str | datetime) -> list[float]:
    """One factor per lead (index = lead - 1) for `is_peak`, from `ml.predict.peak_margins` (ML-11).
    1.0 everywhere for baseline runs, or when the ML package or its calibration file is not there."""
    ones = [1.0] * HORIZON
    # The margins were calibrated for M1's LightGBM only: the CatBoost ensemble uses the plain alert rule.
    if not model_version or model_version in (BASELINE_MODEL, ML_STUB_MODEL) or model_version.startswith("catboost"):
        return ones
    try:
        import pandas as pd
        import ml.predict as mp
        if not hasattr(mp, "peak_margins"):
            return ones
        margins = [float(m) for m in mp.peak_margins(pd.Timestamp(as_of))]
    except Exception:  # never break a forecast or an alert run because of the calibration file
        log.warning("peak margins unavailable, using the plain alert rule", exc_info=True)
        return ones
    return margins if len(margins) == HORIZON and all(0 < m <= 1 for m in margins) else ones


# ---------------------------------------------------------------- baseline model
def _load_history(db: Session, bank_ids: list[str], as_of: datetime) -> dict[tuple[str, str, str], float | None]:
    """{(bank, channel, ts): tx_count} for the 4 weeks before as_of (all the lags the baseline needs)."""
    rows = db.execute(
        select(Tx.bank_id, Tx.channel, Tx.ts, Tx.tx_count).where(
            Tx.bank_id.in_(bank_ids), Tx.ts > _h(as_of, -4 * WEEK), Tx.ts <= to_iso(as_of)
        )
    )
    return {(r.bank_id, r.channel, r.ts): r.tx_count for r in rows}


def baseline_forecast(db: Session, banks: list[Bank], as_of: datetime, rules: list[AlertRule]) -> list[dict]:
    """Seasonal naive: yhat = y(t-168h), fallback y(t-336h), then N.  N = mean of y(t-168k), k=1..4.
    Only data <= as_of is used (t-168 <= as_of for every lead <= 168). No forecast before a channel's launch."""
    hist = _load_history(db, [b.bank_id for b in banks], as_of)
    points = []
    for bank in banks:
        for ch in CHANNELS:
            launch = parse_iso(bank.launch(ch))
            for lead in range(1, HORIZON + 1):
                t = as_of + timedelta(hours=lead)
                if t < launch:
                    continue
                lags = [hist.get((bank.bank_id, ch, _h(t, -WEEK * k))) for k in (1, 2, 3, 4)]
                known = [v for v in lags if v is not None]
                normal = sum(known) / len(known) if known else None
                baseline = lags[0] if lags[0] is not None else lags[1]
                yhat = baseline if baseline is not None else normal
                if yhat is None:  # no history at all yet (channel just launched)
                    continue
                points.append({
                    "bank_id": bank.bank_id, "channel": ch, "ts": to_iso(t), "lead": lead,
                    "yhat": yhat, "lo": yhat * (1 - BAND_PCT), "hi": yhat * (1 + BAND_PCT),
                    "baseline": baseline, "normal": normal,
                    "is_peak": is_peak(yhat, normal, peak_rule(rules, bank.bank_id, ch)),
                    "scenario_yhat": None,
                })
    return points


# ---------------------------------------------------------------- ML model (M1 contract)
def _counting_events(db: Session, bank_id: str) -> list[Event]:
    """Events that count in bank X's main forecast (CLAUDE.md §7.8): calendar confirme/estime,
    declared approuve OF THAT BANK only. Never rejete, never another bank's declared event."""
    return list(db.scalars(select(Event).where(or_(
        and_(Event.source == "calendar", Event.status.in_(["confirme", "estime"])),
        and_(Event.source == "declared", Event.status == "approuve", Event.bank_id == bank_id),
    )).order_by(Event.event_id)))


ML_STUB_MODEL = "ml_stub_seasonal_naive"  # name shown while ml.predict has no MODEL_VERSION (ML-2 stub)


def ml_model_name(as_of: datetime | None = None) -> str:
    """The model label stored on runs. `ml.predict.model_label(as_of)` says which engine is really served at
    that date (final boosters, replay boosters, or baseline if none could be loaded); older ml.predict
    versions only expose `MODEL_VERSION`. We never write "lightgbm" ourselves, so the API can't claim a
    model that isn't actually served."""
    try:
        import ml.predict as mp
    except ImportError:
        return BASELINE_MODEL
    if as_of is not None and hasattr(mp, "model_label"):
        import pandas as pd
        return str(mp.model_label(pd.Timestamp(as_of)))
    return str(getattr(mp, "MODEL_VERSION", ML_STUB_MODEL))


def catboost_ready(as_of: datetime | None = None) -> bool:
    """FORECAST_MODEL=catboost AND the ensemble can serve this origin (package, files, a checkpoint covering it).
    When it can't, runs fall back to LightGBM, and a LightGBM run must not count as "made by the wrong model"
    (it would re-run on every view)."""
    if settings.forecast_model != "catboost":
        return False
    try:
        from ml_catboost.model import CatBoostUnavailable, _models, available_for, is_live
    except ImportError:
        return False
    try:
        if as_of is not None and not available_for(as_of):
            return False
        _models(replay=as_of is not None and not is_live(as_of))
        return True
    except CatBoostUnavailable:
        return False


def switched_banks(db: Session, runs: dict[str, str], as_of: datetime) -> list[str]:
    """Banks whose run was made by the other model than the one FORECAST_MODEL serves now (catboost <-> lightgbm):
    after a switch, the next view recomputes them, live or replay."""
    if not runs:
        return []
    want = catboost_ready(as_of)
    models = dict(db.execute(select(ForecastRun.run_id, ForecastRun.model_version)
                             .where(ForecastRun.run_id.in_(runs.values()))).all())
    return [b for b, run_id in runs.items() if want != (models.get(run_id) or "").startswith("catboost")]


def catboost_forecast(
    db: Session, banks: list[Bank], as_of: datetime, rules: list[AlertRule], *,
    preview_event: Event | None = None, preview_changes: dict | None = None,
) -> tuple[tuple[list[dict], list[dict]], str] | None:
    """The CatBoost ensemble when FORECAST_MODEL=catboost: ((points, explanations), model label), or None when it
    is not selected or can't answer (then LightGBM runs). Peaks use the plain alert rule (`is_peak`)."""
    if settings.forecast_model != "catboost":
        return None
    try:
        import pandas as pd
        from ml_catboost.model import CatBoostUnavailable, model_label
        from backend.app.services import catboost_forecast as cb
    except ImportError:
        log.warning("FORECAST_MODEL=catboost but catboost / ml_catboost is not installed -> LightGBM")
        return None
    try:
        points, explanations = [], []
        for bank in banks:
            frame, effects = cb.forecast_bank(
                db, bank.bank_id, as_of, preview_event_id=preview_event.event_id if preview_event else None,
                preview_changes=preview_changes,
            )
            for r in frame.to_dict("records"):
                normal = _num(r["normal"])
                yhat = float(r["yhat"])
                points.append({
                    "bank_id": r["bank_id"], "channel": r["channel"],
                    "ts": to_iso(pd.Timestamp(r["ts"]).to_pydatetime()), "lead": int(r["lead"]),
                    "yhat": yhat, "lo": float(r["lo"]), "hi": float(r["hi"]),
                    "baseline": _num(r["baseline"]), "normal": normal,
                    "is_peak": is_peak(yhat, normal, peak_rule(rules, bank.bank_id, r["channel"])),
                    "scenario_yhat": _num(r["scenario_yhat"]),
                })
            explanations.extend({
                "bank_id": bank.bank_id, "event_id": x["event_id"], "title": x["title"], "status": x["status"],
                "effect_pct": float(x["effect_pct"]), "effect_lo_pct": _num(x["effect_lo_pct"]),
                "effect_hi_pct": _num(x["effect_hi_pct"]),
                "start": to_iso(pd.Timestamp(x["start"]).to_pydatetime()),
                "end": to_iso(pd.Timestamp(x["end"]).to_pydatetime()),
            } for x in effects)
        return (points, explanations), model_label(as_of)
    except CatBoostUnavailable as exc:
        log.info("CatBoost ensemble not used for as_of=%s (%s) -> LightGBM", to_iso(as_of), exc)
        return None
    except Exception:  # noqa: BLE001 — the demo must never break because of the model
        log.exception("CatBoost ensemble failed -> LightGBM")
        return None


EVENT_TIME_FIELDS = ("created_at", "updated_at", "validated_at")


def _scenario_events(db: Session, bank_id: str) -> list[Event]:
    """Events that only feed the "si approuvé" curve of bank X: its own pending declarations and the
    calendar's `propose` events. Never another bank's pending event (it is not visible to bank X)."""
    return list(db.scalars(select(Event).where(or_(
        and_(Event.source == "calendar", Event.status == "propose"),
        and_(Event.source == "declared", Event.status == "en_attente", Event.bank_id == bank_id),
    ))))


def _events_frame(events: list[Event], as_of: datetime, live: bool):
    """Events as the DataFrame ml.predict expects.

    ml.predict is point-in-time: it ignores an event whose created/updated/validated time is after the
    forecast origin (no peeking at the future in backtests). In the app, a LIVE run (as_of = the AS_OF demo
    clock) stands for "now", and everything stored in the database is known now - but events created in the
    app carry the real wall-clock time, which is after the demo clock. So for a live run only, those times are
    capped at as_of. Replay runs (earlier as_of) keep the real times, so they stay point-in-time."""
    import pandas as pd

    cap = to_iso(as_of)
    rows = []
    for e in events:
        row = {c.name: getattr(e, c.name) for c in Event.__table__.columns}
        if live:
            for field in EVENT_TIME_FIELDS:
                if row[field] and row[field] > cap:  # same fixed +01:00 format -> string order = time order
                    row[field] = cap
        rows.append(row)
    return pd.DataFrame(rows, columns=[c.name for c in Event.__table__.columns])


def _num(value) -> float | None:
    import pandas as pd

    return None if value is None or pd.isna(value) else float(value)


def ml_forecast(
    db: Session, banks: list[Bank], as_of: datetime, *, preview_event: Event | None = None,
    preview_changes: dict | None = None,
) -> tuple[list[dict], list[dict]] | None:
    """Call ml.predict.forecast (+ explain when available) once per bank, so each bank only gets the events it
    may use (CLAUDE.md §7.5, §7.8). Returns (points, explanations), or None when the ML is not available,
    so the caller falls back to the built-in baseline. Event previews compare the current event with
    an in-memory replacement (or removal). They skip general scenarios and explanations."""
    if settings.forecast_model == "baseline":
        return None
    try:
        import pandas as pd
        import ml.predict as mp
    except ImportError:
        log.info("ml.predict not available yet -> baseline")
        return None
    live = as_of == parse_iso(settings.as_of)
    try:
        start = _h(as_of, -6 * WEEK)
        banks_df = pd.DataFrame([{c.name: getattr(b, c.name) for c in Bank.__table__.columns} for b in banks])
        points, explanations = [], []
        for bank in banks:
            hist = pd.read_sql(select(Tx.ts, Tx.bank_id, Tx.channel, Tx.tx_count).where(
                Tx.bank_id == bank.bank_id, Tx.ts > start, Tx.ts <= to_iso(as_of)), db.connection())
            events = _events_frame(_counting_events(db, bank.bank_id), as_of, live)
            scenario = _scenario_events(db, bank.bank_id) if preview_event is None else []
            if preview_event is not None:
                # Use the same snapshot of the selected event for both curves.
                other_events = events.loc[events.event_id.ne(preview_event.event_id)]
                selected = _events_frame([preview_event], as_of, live)
                events = pd.concat([other_events, selected], ignore_index=True).sort_values("event_id")
                alternative = other_events
                if preview_changes is not None:
                    variant = selected.assign(updated_at=to_iso(as_of), **preview_changes)
                    alternative = pd.concat([other_events, variant], ignore_index=True).sort_values("event_id")
            args = dict(history=hist, events=events, banks=banks_df, as_of=pd.Timestamp(as_of),
                        bank_ids=[bank.bank_id],
                        scenario_events=_events_frame(scenario, as_of, live) if scenario else None)
            out = mp.forecast(**args)
            if preview_event is not None:
                after = mp.forecast(**{**args, "events": alternative})
                keys = ["channel", "lead"]
                out["scenario_yhat"] = after.set_index(keys).yhat.reindex(out.set_index(keys).index).to_numpy()
            for r in out.to_dict("records"):
                points.append({
                    "bank_id": r["bank_id"], "channel": r["channel"], "ts": to_iso(pd.Timestamp(r["ts"]).to_pydatetime()),
                    "lead": int(r["lead"]), "yhat": float(r["yhat"]), "lo": float(r["lo"]), "hi": float(r["hi"]),
                    "baseline": _num(r.get("baseline")), "normal": _num(r.get("normal")),
                    "is_peak": bool(r.get("is_peak", False)), "scenario_yhat": _num(r.get("scenario_yhat")),
                })
            if preview_event is None and hasattr(mp, "explain"):
                for x in mp.explain(**args):
                    explanations.append({
                        "bank_id": bank.bank_id, "event_id": x["event_id"], "title": x["title"], "status": x["status"],
                        "effect_pct": float(x["effect_pct"]), "effect_lo_pct": _num(x.get("effect_lo_pct")),
                        "effect_hi_pct": _num(x.get("effect_hi_pct")),
                        "start": to_iso(pd.Timestamp(x["start"]).to_pydatetime()),
                        "end": to_iso(pd.Timestamp(x["end"]).to_pydatetime()),
                    })
        return points, explanations
    except Exception:  # noqa: BLE001 — the demo must never break because of the model
        log.exception("ml.predict failed -> baseline")
        return None


def _forecast_comparison(
    db: Session, bank: Bank, as_of: datetime, event: Event, changes: dict | None,
) -> tuple[list[dict], list[dict]] | None:
    """Use the same CatBoost-to-LightGBM fallback order as the official forecast."""
    chosen = catboost_forecast(db, [bank], as_of, [], preview_event=event, preview_changes=changes)
    if chosen is not None:
        return chosen[0]
    return ml_forecast(db, [bank], as_of, preview_event=event, preview_changes=changes)


def _comparison_totals(
    points: list[dict], requested_channels: list[str], window: tuple[str, str] | None = None,
) -> tuple[list[str], list[dict]]:
    covered = {p["channel"] for p in points if window is None or window[0] <= p["ts"] <= window[1]}
    channels = [channel for channel in requested_channels if channel in covered]
    totals = {}
    for point in points:
        if point["channel"] in channels:
            key = (point["lead"], point["ts"])
            total = totals.setdefault(key, [0.0, 0.0])
            total[0] += point["yhat"]
            total[1] += point["yhat"] if point["scenario_yhat"] is None else point["scenario_yhat"]
    return channels, [
        {"ts": ts, "lead": lead, "yhat": round(current, 1), "scenario_yhat": round(scenario, 1)}
        for (lead, ts), (current, scenario) in sorted(totals.items())
    ]


def preview_approval(db: Session, event: Event, impact: str | None = None) -> dict:
    """Compare hourly volumes on the event's channels using a single live origin. No stored run is needed."""
    as_of = check_as_of(None)
    start = parse_iso(event.start).replace(minute=0, second=0, microsecond=0)
    end = parse_iso(event.end).replace(minute=0, second=0, microsecond=0)
    start_iso, end_iso = to_iso(start), to_iso(end)
    forecast_start, forecast_end = _h(as_of, 1), _h(as_of, HORIZON)
    event_start, event_end = max(start_iso, forecast_start), min(end_iso, forecast_end)
    preview = {
        "as_of": to_iso(as_of), "bank_id": event.bank_id, "channels": [],
        "window": (event_start, event_end) if event_start <= event_end else None,
        "phases": {}, "fallback": False, "points": [],
    }

    try:
        from ml.config import DECLARED_PHASE_HOURS
    except ImportError:
        DECLARED_PHASE_HOURS = 0
    margin = DECLARED_PHASE_HOURS if settings.forecast_model != "baseline" else 0
    if settings.forecast_model == "catboost":
        margin = HORIZON  # the ensemble measures proximity to high-impact events up to 168 hours away
    first = max(_h(start, -margin), forecast_start)
    last = min(_h(end, margin), forecast_end)
    if first > last:
        return preview

    bank = db.get(Bank, event.bank_id)
    changes = {"status": "approuve", "validated_at": to_iso(as_of)}
    if impact is not None:
        changes["impact"] = impact
    result = _forecast_comparison(db, bank, as_of, event, changes)
    preview["fallback"] = result is None
    if result is None:
        if preview["window"] is None:
            return preview
        first, last = event_start, event_end
        points = baseline_forecast(db, [bank], as_of, [])
    else:
        points = result[0]
    channels, comparison = _comparison_totals(points, event.channel_list, (first, last))
    phases = {"before": [], "during": [], "after": []}
    for point in comparison:
        ts = point["ts"]
        if start_iso <= ts <= end_iso:
            phases["during"].append(ts)
        elif point["yhat"] != point["scenario_yhat"]:
            phases["before" if ts < start_iso else "after"].append(ts)

    preview["phases"] = {name: (hours[0], hours[-1]) for name, hours in phases.items() if hours}
    if preview["phases"]:
        preview["channels"] = channels
        preview["points"] = comparison
    return preview


def compare_calendar_event(db: Session, event: Event, bank_id: str, changes: dict | None) -> dict:
    """Compare an existing event and a single hypothetical change over the live forecast horizon."""
    as_of = check_as_of(None)
    bank = db.get(Bank, bank_id)
    result = _forecast_comparison(db, bank, as_of, event, changes)
    points = result[0] if result is not None else baseline_forecast(db, [bank], as_of, [])
    channels, comparison = _comparison_totals(points, event.channel_list)
    return {
        "as_of": to_iso(as_of), "bank_id": bank_id, "channels": channels, "fallback": result is None,
        "points": comparison,
        "scenario_period": (changes.get("start", event.start), changes.get("end", event.end))
        if changes is not None else None,
    }


# ---------------------------------------------------------------- runs
def _next_run_id(db: Session) -> str:
    last = db.scalar(select(func.max(ForecastRun.run_id)))
    n = int(last.split("_")[1]) + 1 if last else 1
    return f"RUN_{n:04d}"


# One run is created at a time. Without this, two requests arriving together (the dashboard asks for
# /forecasts and /forecasts/summary at once) both pick the same next RUN_xxxx id and the 2nd one fails.
# The API runs as one process on SQLite, so a lock inside the process is enough. RLock: ensure_runs
# holds it while calling create_run.
_RUN_LOCK = threading.RLock()


def create_run(db: Session, user: User, bank_ids: list[str], as_of: datetime, reason: str | None = None) -> ForecastRun:
    with _RUN_LOCK:
        return _create_run(db, user, bank_ids, as_of, reason)


def calculate_forecast(
    db: Session, banks: list[Bank], as_of: datetime, rules: list[AlertRule],
) -> tuple[list[dict], list[dict], str]:
    """Compute the forecast through the normal fallback chain, without saving a run."""
    chosen = catboost_forecast(db, banks, as_of, rules)
    if chosen is not None:
        (points, explanations), model = chosen
        return points, explanations, model
    if (result := ml_forecast(db, banks, as_of)) is not None:
        points, explanations = result
        return points, explanations, ml_model_name(as_of)
    return baseline_forecast(db, banks, as_of, rules), [], BASELINE_MODEL


def _create_run(db: Session, user: User, bank_ids: list[str], as_of: datetime, reason: str | None = None) -> ForecastRun:
    """Compute + store a run for these banks, generate its alerts, audit it, commit. Returns the run.
    Alerts only for runs at the demo clock (AS_OF): a replay run looks at the past and must not
    replace today's alerts. The new alerts are in `run.alerts_created` (list of Alert).
    `reason` explains an automatic re-run in the audit row (e.g. "DEC_0051 : APPROVE")."""
    from backend.app.services import alerts  # here, not at the top: alerts.py imports this module

    # The run is stamped with the time it STARTED: a change made while the model computes is newer
    # than the run, so stale_banks() sees it and the next view recomputes.
    started = to_iso(now())
    banks = list(db.scalars(select(Bank).where(Bank.bank_id.in_(bank_ids)).order_by(Bank.bank_id)))
    rules = list(db.scalars(select(AlertRule)))

    points, explanations, model = calculate_forecast(db, banks, as_of, rules)

    run = ForecastRun(run_id=_next_run_id(db), as_of=to_iso(as_of), created_at=started,
                      created_by=user.user_id, bank_ids=",".join(bank_ids), model_version=model, scenario=False)
    db.add(run)
    db.flush()
    if points:
        db.execute(insert(ForecastPoint), [{**p, "run_id": run.run_id} for p in points])
    if explanations:
        db.execute(insert(ForecastExplanation), [{**x, "run_id": run.run_id} for x in explanations])
    is_now = as_of == parse_iso(settings.as_of)
    run.alerts_created = alerts.generate_for_run(db, run) if is_now else []
    audit.record(db, entity_type="forecast", entity_id=run.run_id, action="FORECAST_RUN", actor_user_id=user.user_id,
                 comment=(f"auto ({reason}) " if reason else "") +
                         f"as_of={run.as_of} banks={run.bank_ids} model={model} points={len(points)} "
                         f"explanations={len(explanations)} "
                         f"alerts={len(run.alerts_created)}")
    db.commit()
    return run


def latest_runs(db: Session, bank_ids: list[str], as_of: datetime) -> dict[str, str]:
    """{bank_id: run_id} = newest stored run for each bank at this as_of."""
    rows = db.execute(
        select(ForecastPoint.bank_id, func.max(ForecastPoint.run_id))
        .join(ForecastRun, ForecastRun.run_id == ForecastPoint.run_id)
        .where(ForecastRun.as_of == to_iso(as_of), ForecastRun.scenario.is_(False), ForecastPoint.bank_id.in_(bank_ids))
        .group_by(ForecastPoint.bank_id)
    )
    return dict(rows.all())


def is_live(as_of: datetime) -> bool:
    """True for the demo clock (AS_OF). Earlier origins are replays: they only use what was known then."""
    return as_of == parse_iso(settings.as_of)


def stale_banks(db: Session, runs: dict[str, str], same_second: bool = False) -> list[str]:
    """Banks whose latest run is older than a change that affects their forecast:
    - an event that counts for the bank (calendar events, or the bank's own declared events) was created,
      edited, approved or rejected. Own pending events count too: they feed the "si approuvé" curve;
    - an alert rule changed (the peaks and alerts depend on it).
    (A FORECAST_MODEL switch is handled by switched_banks.)
    Uses the timestamps the server writes on every change (events) and the audit log (rules).
    Timestamps are to the second. A run that started in the same second as a change may or may not include it:
    - same_second=True (the background refresh triggered BY that change): treat it as not included -> re-run;
    - same_second=False (the safety net when a forecast is viewed): treat it as included, otherwise every
      change would cost a second, useless run (the background refresh already covers that change)."""
    if not runs:
        return []
    started = dict(db.execute(select(ForecastRun.run_id, ForecastRun.created_at)
                              .where(ForecastRun.run_id.in_(runs.values()))).all())
    rules_changed = db.scalar(select(func.max(AuditLog.action_timestamp)).where(
        AuditLog.action == "RULE_UPDATE", AuditLog.entity_id.like("alert_rule_%")))
    stale = []
    for bank_id, run_id in runs.items():
        changed = db.scalar(select(func.max(func.max(Event.updated_at, Event.created_at,
                                                     func.coalesce(Event.validated_at, ""))))
                            .where(or_(Event.source == "calendar", Event.bank_id == bank_id)))
        last = max(x for x in (changed, rules_changed, "") if x is not None)
        if last > started[run_id] or (same_second and last == started[run_id]):
            stale.append(bank_id)
    return stale


def ensure_runs(db: Session, user: User, bank_ids: list[str], as_of: datetime) -> dict[str, str]:
    """Latest run per bank, always up to date:
    - banks with no run yet at this as_of get one now (so the dashboard never starts empty);
    - at the demo clock, banks whose run is older than an event or alert-rule change are recomputed
      (safety net behind refresh_after_change, so a forecast is never shown out of date).
    Waiting on _RUN_LOCK also means a re-run already in progress (background) is awaited, not duplicated."""
    def todo(runs):
        missing = [b for b in bank_ids if b not in runs]
        return missing + switched_banks(db, runs, as_of) + (stale_banks(db, runs) if is_live(as_of) else [])

    runs = latest_runs(db, bank_ids, as_of)
    if not todo(runs):
        return runs
    with _RUN_LOCK:
        db.expire_all()  # another request (or the background refresh) may have run it while we waited
        runs = latest_runs(db, bank_ids, as_of)
        banks = todo(runs)
        if banks:
            create_run(db, user, sorted(set(banks)), as_of, reason="données modifiées depuis la dernière prévision")
            runs = latest_runs(db, bank_ids, as_of)
    return runs


def affected_banks(db: Session, event: Event | None = None) -> list[str]:
    """Banks whose forecast an event change affects: its own bank for a declared event, every bank for a
    calendar event (and for alert-rule changes, event=None)."""
    if event is not None and event.source == "declared" and event.bank_id:
        return [event.bank_id]
    return list(db.scalars(select(Bank.bank_id).order_by(Bank.bank_id)))


def refresh_after_change(user_id: str, bank_ids: list[str], reason: str) -> None:
    """Re-run the forecast of these banks at the demo clock, so a change shows without anyone pressing a button.
    Called as a FastAPI background task: it runs right after the response is sent (the user doesn't wait),
    with its own DB session. Only the banks still out of date are recomputed (a second change made in the
    meantime is covered by the same run). A failure is logged: the next forecast view recomputes anyway."""
    from backend.app.db import SessionLocal  # here: keeps this module importable without opening the DB

    try:
        with SessionLocal() as db, _RUN_LOCK:
            user = db.get(User, user_id)
            as_of = check_as_of(None)
            runs = latest_runs(db, bank_ids, as_of)
            banks = [b for b in bank_ids if b not in runs] + stale_banks(db, runs, same_second=True)
            if user is not None and banks:
                create_run(db, user, sorted(set(banks)), as_of, reason=reason)
    except Exception:  # noqa: BLE001 — never break the request that triggered it
        log.exception("automatic forecast refresh failed (%s)", reason)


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
                        func.sum(func.coalesce(ForecastPoint.scenario_yhat, ForecastPoint.yhat)), None),
               # how many bank x channel series of the total reach the alert rule at that hour
               func.sum(func.iif(ForecastPoint.is_peak, 1, 0)))
        .where(or_(*[and_(ForecastPoint.bank_id == b, ForecastPoint.run_id == r) for b, r in runs.items()]),
               ForecastPoint.lead <= horizon)
        .group_by(ForecastPoint.ts, ForecastPoint.lead)
        .order_by(ForecastPoint.lead)
    )
    if channel != "ALL":
        q = q.where(ForecastPoint.channel == channel)

    rules = list(db.scalars(select(AlertRule)))
    rule = peak_rule(rules, None if bank_label == "ALL" else bank_label, None if channel == "ALL" else channel)
    labels = set(db.scalars(select(ForecastRun.model_version).where(ForecastRun.run_id.in_(list(runs.values())))))
    margins = peak_margins(labels.pop(), as_of) if len(labels) == 1 else [1.0] * HORIZON

    replay = as_of < parse_iso(settings.as_of)
    obs = observed(db, list(runs), channel, _h(as_of, 1), _h(as_of, horizon)) if replay else {}

    out = []
    for ts, lead, yhat, lo, hi, baseline, normal, scen, alert_series in db.execute(q):
        out.append({
            "ts": ts, "lead": lead, "yhat": round(yhat, 1), "lo": round(lo, 1), "hi": round(hi, 1),
            "baseline": None if baseline is None else round(baseline, 1),
            "normal": None if normal is None else round(normal, 1),
            "observed": obs.get(ts),
            "is_peak": is_peak(yhat, normal, rule, margins[lead - 1]),
            "scenario_yhat": None if scen is None or not scenario else round(scen, 1),
            "alert_series": int(alert_series or 0),
        })
    return out
