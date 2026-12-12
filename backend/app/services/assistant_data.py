"""Read platform evidence for the assistant without saving forecasts or alerts."""
import csv
import json
import logging
from collections import defaultdict
from datetime import datetime
from functools import lru_cache

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.codes import code
from backend.app.config import ROOT
from backend.app.models import AlertRule, Bank, Event, ForecastRun, TransactionHourly
from backend.app.routers.model import CATBOOST_METRICS_FILE, METRICS_FILE
from backend.app.services import alerts, deviations, forecasting as fc
from backend.app.timeutil import parse_iso, to_iso

log = logging.getLogger(__name__)


def saved_runs(db: Session, bank_ids: list[str], origin: datetime) -> dict[str, str]:
    runs = fc.latest_runs(db, bank_ids, origin)
    if len(runs) != len(bank_ids) or fc.switched_banks(db, runs, origin):
        return {}
    return {} if fc.is_live(origin) and fc.stale_banks(db, runs) else runs


def calculate(db: Session, bank_ids: list[str], origin: datetime) -> tuple[list[dict], list[dict], str]:
    banks = list(db.scalars(select(Bank).where(Bank.bank_id.in_(bank_ids)).order_by(Bank.bank_id)))
    return fc.calculate_forecast(db, banks, origin, list(db.scalars(select(AlertRule))))


def preview_peak_windows(db: Session, bank_ids: list[str], origin: datetime) -> tuple[list[dict], set[str]]:
    """Use the notification rules for banks whose forecasts have yet to be saved."""
    banks = list(db.scalars(select(Bank).where(Bank.bank_id.in_(bank_ids)).order_by(Bank.bank_id)))
    rules = list(db.scalars(select(AlertRule)))
    points, _, model = fc.calculate_forecast(db, banks, origin, rules)
    by_bank = defaultdict(list)
    for point in points:
        by_bank[point["bank_id"]].append(point)
    margins = fc.peak_margins(model, origin)
    windows = [window for bank in banks
               for window in alerts.build_alerts(by_bank[bank.bank_id], bank, rules, [], margins)]
    return windows, {point["channel"] for point in points}


def _total(rows: list[dict], key: str) -> float | None:
    values = [row[key] for row in rows if row[key] is not None]
    return sum(values) if values else None


def _calculated_points(db, rows, bank_ids, bank_id, channel, origin, model):
    groups = defaultdict(list)
    for row in rows:
        if row["bank_id"] in bank_ids and channel in ("ALL", row["channel"]):
            groups[row["ts"], row["lead"]].append(row)
    if not groups:
        return []

    rules = list(db.scalars(select(AlertRule)))
    rule_bank = None if bank_id == "ALL" else bank_id
    rule_channel = None if channel == "ALL" else channel
    rule = fc.peak_rule(rules, rule_bank, rule_channel)
    margins = fc.peak_margins(model, origin)
    observed = fc.observed(db, bank_ids, channel, min(groups)[0], max(groups)[0]) if not fc.is_live(origin) else {}
    points = []
    for (ts, lead), series in sorted(groups.items()):
        yhat, normal = _total(series, "yhat"), _total(series, "normal")
        values = {name: _total(series, name) for name in ("yhat", "lo", "hi", "normal", "baseline")}
        points.append({
            "ts": ts, "lead": lead, "observed": observed.get(ts),
            "is_peak": fc.is_peak(yhat, normal, rule, margins[lead - 1]),
            **{name: round(value, 1) if value is not None else None for name, value in values.items()},
        })
    return points


def snapshot(
    db: Session, bank_ids: list[str], bank_id: str, channel: str, origin: datetime, *,
    runs: dict[str, str] | None = None, calculated: tuple[list[dict], list[dict], str] | None = None,
) -> dict:
    if runs is None and calculated is None:
        runs = saved_runs(db, bank_ids, origin)
    common = {"bank_id": bank_id, "channel": channel, "as_of": to_iso(origin)}
    if runs:
        versions = set(db.scalars(select(ForecastRun.model_version).where(ForecastRun.run_id.in_(runs.values()))))
        return {
            **common, "run_id": max(runs.values()), "model": next(iter(versions)) if len(versions) == 1 else "",
            "points": fc.read_points(db, runs, channel, fc.HORIZON, bank_id, origin, scenario=False),
            "explanations": fc.read_explanations(db, runs),
        }
    rows, effects, model = calculated if calculated is not None else calculate(db, bank_ids, origin)
    return {
        **common, "run_id": None, "calculated": True, "model": model,
        "points": _calculated_points(db, rows, bank_ids, bank_id, channel, origin, model),
        "explanations": [effect for effect in effects if effect["bank_id"] in bank_ids],
    }


def replay_deviations(db: Session, bank_ids: list[str], origin: datetime, as_of: datetime, events: list[Event]):
    runs = saved_runs(db, bank_ids, origin)
    if runs:
        return deviations.for_banks(db, runs, as_of), runs, None

    calculated = calculate(db, bank_ids, origin)
    by_bank = defaultdict(list)
    for row in calculated[0]:
        by_bank[row["bank_id"]].append(row)
    minimum = deviations.min_volume(db)
    items = [
        item for bank in bank_ids
        for item in deviations.find_observed(db, by_bank[bank], bank, as_of, events, minimum)
    ]
    return items, {}, calculated


def history_span(db: Session, bank_ids: list[str], channel: str, origin: datetime) -> int | None:
    tx = TransactionHourly
    query = select(func.min(tx.ts)).where(
        tx.bank_id.in_(bank_ids), tx.ts <= to_iso(origin), tx.tx_count.is_not(None),
    ).group_by(tx.bank_id, tx.channel)
    if channel != "ALL":
        query = query.where(tx.channel == channel)
    starts = list(db.scalars(query))
    return int((origin - parse_iso(max(starts))).total_seconds() // 3600) if starts else None


@lru_cache(maxsize=2)
def metrics(model: str) -> dict | None:
    path = CATBOOST_METRICS_FILE if model.startswith("catboost") else METRICS_FILE
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return None


@lru_cache(maxsize=1)
def historical_labels() -> list[dict]:
    path = ROOT / "data" / "raw" / "peak_labels_train.csv"
    try:
        with path.open(encoding="utf-8", newline="") as stream:
            return [{**row, "label_type": code(row["label_type"])} for row in csv.DictReader(stream)]
    except OSError:
        return []


_TIME_GROUPS = {
    "Heure de la journée": ("hour", "hour_cat", "sin_day", "cos_day"),
    "Jour de la semaine": (
        "weekday", "weekday_cat", "business_day_position", "is_weekend", "sin_week", "cos_week",
    ),
    "Position dans le mois": (
        "monthday", "week_of_month", "weekday_in_month", "is_month_start", "is_month_end", "days_to_month_end",
    ),
    "Saison dans l’année": ("month", "quarter", "sin_year", "cos_year"),
}
_TIME_LABELS = {feature: name for name, features in _TIME_GROUPS.items() for feature in features}


def _factor(name: str, event_features: dict) -> tuple[str, str]:
    if name in _TIME_LABELS:
        return _TIME_LABELS[name], "seasonal"
    if name in event_features:
        if name.startswith(("cal_", "decl_")):
            return event_features[name].capitalize(), "event"
        return "Contexte des événements", "event"
    if name.startswith(("same_", "comparable_", "tx_lag_")):
        return "Volumes aux heures comparables", "seasonal"
    if name.startswith(("tx_", "relative_", "bank_relative_")) or name == "decline_rate_at_origin":
        return "Activité récente", "other"
    return "Caractéristiques de la série", "other"


def catboost_drivers(
    db: Session, forecast: dict, bank_ids: list[str], origin: datetime, hours: list[datetime],
) -> tuple[list[dict], dict[str, dict[str, float]]]:
    """Calculate attributions for the requested scope and hour. The assistant checks reconciliation."""
    if not forecast["model"].startswith("catboost") or not hours or not forecast["points"]:
        return [], {}
    try:
        from ml_catboost import model
        from ml_catboost.events import EVENT_FEATURES
        from backend.app.services.catboost_forecast import model_inputs, replay_history

        totals = {}
        event_effects = defaultdict(lambda: defaultdict(float))
        for bank in bank_ids:
            calendar, declarations, audit = model_inputs(db, bank)
            history = None if model.is_live(origin) else replay_history(db, bank, origin)
            for ts, ref, features, effects in model.hourly_contributions(
                as_of=origin, bank_id=bank, calendar=calendar, declarations=declarations, audit=audit,
                history=history, hours=hours, channel=forecast["channel"],
            ):
                stamp = to_iso(ts)
                total = totals.setdefault(stamp, {
                    "run_id": forecast["run_id"] or forecast["as_of"], "bank_id": forecast["bank_id"],
                    "channel": forecast["channel"], "ts": stamp, "reference_tx_per_hour": 0.0,
                    "factors": defaultdict(float),
                })
                total["reference_tx_per_hour"] += ref
                for feature, value in features.items():
                    total["factors"][_factor(feature, EVENT_FEATURES)] += value
                for event_id, effect in effects.items():
                    event_effects[stamp][event_id] += effect

        records = []
        for total in totals.values():
            factors = total.pop("factors")
            records.append({**total, "contributions": [
                {"label": label, "group": group, "tx_per_hour": value}
                for (label, group), value in factors.items() if value
            ]})
        return records, event_effects
    except Exception:  # Contribution rendering must leave the underlying forecast available.
        log.warning("CatBoost assistant attribution unavailable", exc_info=True)
        return [], {}
