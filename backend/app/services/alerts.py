"""Alert engine (BE-8, ARCHITECTURE.md §4). Runs after every forecast run at the demo clock.

WORDING (CLAUDE.md §7.1): the title is ALWAYS "Pic de volume attendu". We never claim an infrastructure will
fail. A capacity comparison is only an explicit ratio: "Prévision = 92 % de la capacité nominale".
The system only SUGGESTS a verification ("Vérifier…"). A human acknowledges the alert.

- one alert per group of peak hours, per bank × channel and per bank total (channel = None). Hours separated
  by a short dip (up to MAX_GAP_HOURS below the threshold) stay in the same group: one event = one alert (BUG-02)
- peak hour: yhat >= N*(1+pct) and yhat >= min_volume, or yhat >= abs_threshold   (rules: alert_rules)
  + on the bank total only: yhat >= capacity_pct % of capacity_tx_per_hour
- horizon = lead of the first hour: 1 -> "1h", <= 24 -> "24h", else "168h"
- priority: haute if >= +60 %, or capacity >= 90 %, or (lead <= 24 and >= +40 %); moyenne if >= +30 %; else basse
- a new run marks the open ("nouvelle") alerts of the same banks as "remplacee"
"""
from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.models import Alert, AlertRule, Bank, Event, ForecastPoint, ForecastRun
from backend.app.services.forecasting import _counting_events, is_peak, peak_rule
from backend.app.timeutil import parse_iso, to_iso

TITLE = "Pic de volume attendu"
STATUS_FR = {"confirme": "confirmé", "estime": "estimé", "approuve": "approuvé"}
ACTIONS = {
    "GAB": "Vérifier l'approvisionnement en espèces des GAB",
    "ECOMMERCE": "Vérifier la supervision de la passerelle e-commerce et l'astreinte",
    "TPE": "Prévenir le support commerçants",
    "MOBILE": "Vérifier la supervision de l'application mobile",
    "GUICHET": "Prévoir le renfort des agences",
    None: "Vérifier la supervision des canaux et l'astreinte de la banque",  # bank total
}
CAPACITY_ACTION = "Vérifier la marge de capacité avec l'équipe infrastructure"
MAX_GAP_HOURS = 2  # a dip of 1 or 2 hours inside a peak period does not split the alert


# ---------------------------------------------------------------- small helpers
def _fmt(n: float) -> str:
    """15790.4 -> '15 790' (French thousands separator)."""
    return f"{round(n):,}".replace(",", " ")


def horizon_of(lead: int) -> str:
    return "1h" if lead <= 1 else "24h" if lead <= 24 else "168h"


def priority_of(pct: float, first_lead: int, capacity_pct: float | None) -> str:
    if pct >= 60 or (capacity_pct is not None and capacity_pct >= 90) or (first_lead <= 24 and pct >= 40):
        return "haute"
    if pct >= 30:
        return "moyenne"
    return "basse"


def _pct(yhat: float, normal: float | None) -> float:
    return round((yhat / normal - 1) * 100, 1) if normal else 0.0


def _groups(points: list[dict], max_gap: int = MAX_GAP_HOURS) -> list[list[dict]]:
    """Split the flagged hours of one series into groups. A new group starts only when more than `max_gap`
    unflagged hours separate two flagged hours. Without this, one 12-hour event whose forecast dips for an hour
    made 4 alerts on the same channel (BUG-02)."""
    groups, current = [], []
    for p in points:
        if current and p["lead"] - current[-1]["lead"] > max_gap + 1:
            groups.append(current)
            current = []
        current.append(p)
    return groups + ([current] if current else [])


def _linked(events: list[Event], channel: str | None, start: str, end: str) -> list[Event]:
    """Counting events overlapping the alert window (and its channel, unless it's the bank total)."""
    return [e for e in events if e.start <= end and e.end >= start and (channel is None or channel in e.channel_list)]


# ---------------------------------------------------------------- engine (pure: easy to test)
def build_alerts(points: list[dict], bank: Bank, rules: list[AlertRule], events: list[Event],
                 margins: list[float] | None = None) -> list[dict]:
    """points = one bank's forecast points (bank_id, channel, ts, lead, yhat, normal, optional hi).
    Optional margins are used in alert benchmarks. Returns alert dicts."""
    series: dict[str | None, dict[int, dict]] = defaultdict(dict)
    for p in points:
        series[p["channel"]][p["lead"]] = p
        tot = series[None].setdefault(p["lead"], {"ts": p["ts"], "lead": p["lead"], "yhat": 0.0, "normal": 0.0,
                                                  "hi": None})
        tot["yhat"] += p["yhat"]
        tot["normal"] = None if tot["normal"] is None or p["normal"] is None else tot["normal"] + p["normal"]

    out = []
    for channel, by_lead in series.items():
        rule = peak_rule(rules, bank.bank_id, channel)
        flagged = []
        for lead in sorted(by_lead):
            p = by_lead[lead]
            cap = p["yhat"] / bank.capacity_tx_per_hour * 100 if channel is None and bank.capacity_tx_per_hour else None
            cap_hit = cap is not None and cap >= rule.capacity_pct
            margin = margins[lead - 1] if margins and 0 < lead <= len(margins) else 1.0
            if is_peak(p["yhat"], p["normal"], rule, margin) or cap_hit:
                flagged.append({**p, "cap": cap if cap_hit else None})

        for g in _groups(flagged):
            top = max(g, key=lambda q: q["yhat"])
            pct = _pct(top["yhat"], top["normal"])
            caps = [q["cap"] for q in g if q["cap"] is not None]
            cap_pct = round(max(caps), 1) if caps else None
            linked = _linked(events, channel, g[0]["ts"], g[-1]["ts"])

            reason = (f"Prévision max {_fmt(top['yhat'])} tx/h" if len(g) > 1 else f"Prévision {_fmt(top['yhat'])} tx/h")
            reason += f", {'+' if pct >= 0 else ''}{pct:g} % vs niveau habituel"
            if pct < rule.pct_increase and top.get("hi") is not None and top["normal"]:
                # announced by the calibrated trigger (ML-11): the central forecast is under the peak level, so
                # show the top of the uncertainty range and say it is a possible peak, not a certainty
                hi_pct = _pct(top["hi"], top["normal"])
                reason += (f" ; haut de la fourchette {_fmt(top['hi'])} tx/h ({'+' if hi_pct >= 0 else ''}{hi_pct:g} %)"
                           " : pic possible")
            if cap_pct is not None:
                reason += f" ; Prévision = {cap_pct:g} % de la capacité nominale ({_fmt(bank.capacity_tx_per_hour)} tx/h)"
            if linked:
                reason += " ; lié à : " + ", ".join(
                    f"{e.event_id} {e.title} ({STATUS_FR.get(e.status, e.status)})" for e in linked)

            out.append({
                "bank_id": bank.bank_id, "channel": channel, "start": g[0]["ts"], "end": g[-1]["ts"],
                "horizon": horizon_of(g[0]["lead"]), "priority": priority_of(pct, g[0]["lead"], cap_pct),
                "title": TITLE, "reason": reason,
                "suggested_action": CAPACITY_ACTION if cap_pct is not None else ACTIONS[channel],
                "pct_vs_normal": pct, "capacity_pct": cap_pct,
                "linked_event_ids": ",".join(e.event_id for e in linked), "status": "nouvelle",
            })
    return out


def _run_points(db: Session, run_id: str, bank_id: str) -> list[dict]:
    rows = db.execute(
        select(ForecastPoint.channel, ForecastPoint.ts, ForecastPoint.lead, ForecastPoint.yhat,
               ForecastPoint.normal, ForecastPoint.hi)
        .where(ForecastPoint.run_id == run_id, ForecastPoint.bank_id == bank_id)
    )
    return [dict(row) for row in rows.mappings()]


def forecast_alert_windows(db: Session, runs: dict[str, str], channel: str,
                           origin: datetime, horizon: int) -> list[dict]:
    """Read live alerts for the selected bank runs or evaluate the same rules for a dated view."""
    if not runs:
        return []
    end = to_iso(origin + timedelta(hours=horizon))
    if origin == parse_iso(settings.as_of):
        query = select(Alert.bank_id, Alert.channel, Alert.start, Alert.end, Alert.priority, Alert.capacity_pct).where(
            or_(*[and_(Alert.bank_id == bank_id, Alert.run_id == run_id) for bank_id, run_id in runs.items()]),
            Alert.status != "remplacee", Alert.start <= end,
        )
        if channel != "ALL":
            query = query.where(Alert.channel == channel)
        return [dict(row) for row in db.execute(query).mappings()]

    rules = list(db.scalars(select(AlertRule)))
    banks = db.scalars(select(Bank).where(Bank.bank_id.in_(runs)))
    return [
        window for bank in banks
        for window in build_alerts(_run_points(db, runs[bank.bank_id], bank.bank_id), bank, rules, [])
        if (channel == "ALL" or window["channel"] == channel) and window["start"] <= end
    ]


# ---------------------------------------------------------------- persistence
def _next_alert_number(db: Session) -> int:
    last = db.scalar(select(func.max(Alert.alert_id)))
    return int(last.split("_")[1]) + 1 if last else 1


def generate_for_run(db: Session, run: ForecastRun) -> list[Alert]:
    """Supersede the open alerts of these banks, then store the new ones. The caller commits."""
    bank_ids = run.bank_ids.split(",")
    db.execute(update(Alert).where(Alert.bank_id.in_(bank_ids), Alert.status == "nouvelle")
               .values(status="remplacee"))
    rules = list(db.scalars(select(AlertRule)))
    n = _next_alert_number(db)
    created = []
    for bank in db.scalars(select(Bank).where(Bank.bank_id.in_(bank_ids)).order_by(Bank.bank_id)):
        points = _run_points(db, run.run_id, bank.bank_id)
        for a in build_alerts(points, bank, rules, _counting_events(db, bank.bank_id)):
            alert = Alert(alert_id=f"ALR_{n:04d}", run_id=run.run_id, **a)
            n += 1
            db.add(alert)
            created.append(alert)
    db.flush()
    return created
