"""Assistant questions and drafts grounded in the signed-in user's platform data."""
import re
from datetime import datetime, timedelta
from importlib import import_module
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from backend.app.codes import CHANNELS, slug
from backend.app.config import settings
from backend.app.db import get_db
from backend.app.models import Alert, AlertRule, Bank, Event, EventCategory, ForecastRun, User
from backend.app.routers.alerts import PRIORITY_ORDER, alert_out
from backend.app.routers.events import calendar_scenario
from backend.app.routers.forecasts import Channel
from backend.app.scope import allowed_bank_ids, can_see_event, resolve_bank_ids
from backend.app.security import get_current_user
from backend.app.services import assistant_data as data, assistant_provider as provider, deviations, validation
from backend.app.services import forecasting as fc
from backend.app.timeutil import parse_iso, to_iso

# The standalone package lives in the repo's ai-assistant directory.
answers = import_module("ai-assistant.forecast_assistant")
router = APIRouter(prefix="/assistant", tags=["assistant"])

_EVENT_ID = re.compile(r"\b(?:CAL|DEC)_\d+\b", re.I)
_ALERT_ID = re.compile(r"\bALR_\d+\b", re.I)
_DEVIATION_ID = re.compile(r"\bDEV_(BNK_\d+)_(\w+)_\d{10}_[HB]\b", re.I)
_BANK_ID = re.compile(r"\bBNK_\d+\b", re.I)
_MONTH_IN_TEXT = re.compile(
    r"\b(?:janvier|fevrier|mars|avril|mai|juin|juillet|aout|septembre|octobre|novembre|decembre|"
    r"january|february|march|april|may|june|july|august|september|october|november|december|"
    r"ce-mois|mois-prochain)\b",
)
_NUMERIC_DATE = re.compile(r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2})\b")


class Reference(BaseModel):
    type: Literal["alert", "event", "deviation"]
    id: str = Field(min_length=1, max_length=40)


class QuestionIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    question: str = Field(min_length=1, max_length=2000)
    bank_id: str | None = Field(None, max_length=10)
    channel: Channel = "ALL"
    reference: Reference | None = None


class DraftIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    text: str = Field(min_length=1, max_length=2000)


def _reply(status: str, answer: str, **fields) -> dict:
    return {"status": status, "answer": answer, "sources": [], **fields}


def _timestamp(value: str | None) -> datetime | None:
    if not value or not re.match(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}", value):
        return None
    try:
        return parse_iso(value)
    except (ValueError, OverflowError):
        return None


def _last_id(pattern: re.Pattern, text: str) -> str | None:
    match = list(pattern.finditer(text))
    return match[-1][0].upper() if match else None


def _events(db: Session, user: User, bank_ids: list[str]) -> list[Event]:
    rows = db.scalars(select(Event).where(
        or_(Event.source == "calendar", Event.bank_id.in_(bank_ids)),
    ).order_by(Event.start, Event.event_id))
    return [event for event in rows if can_see_event(user, event)]


def _event(event: Event) -> dict:
    return {
        "event_id": event.event_id, "title": event.title, "bank_id": event.bank_id, "source": event.source,
        "status": event.status, "start": event.start, "end": event.end, "channels": event.channel_list,
        "impact": event.impact, "category": event.category, "confidence": event.confidence,
    }


def _event_source(event: Event) -> dict:
    return {"type": "event", "id": event.event_id, "title": event.title, "bank_id": event.bank_id, "start": event.start}


def _categories(db: Session, user: User) -> dict[str, str]:
    source = "calendar" if user.role == validation.CENTRAL else "declared"
    return dict(db.execute(select(EventCategory.code, EventCategory.label_fr)
                           .where(EventCategory.source == source)).all())


def _context(db: Session, user: User, bank_id: str, channel: str, reference: Reference | None = None) -> dict:
    allowed = allowed_bank_ids(user)
    banks = dict(db.execute(select(Bank.bank_id, Bank.name).where(Bank.bank_id.in_(allowed))).all())
    context = {
        "as_of": to_iso(settings.as_of), "bank_id": bank_id, "channel": channel,
        "banks": banks, "channels": CHANNELS, "draft_categories": _categories(db, user),
    }
    if reference is None:
        return context
    if reference.type == "event":
        event = db.get(Event, reference.id)
        valid = event is not None and can_see_event(user, event) and (
            event.source == "calendar" or event.bank_id in allowed
        )
    elif reference.type == "alert":
        alert = db.get(Alert, reference.id)
        valid = alert is not None and alert.bank_id in allowed
    else:
        match = _DEVIATION_ID.fullmatch(reference.id)
        valid = match is not None and match[1].upper() in allowed and match[2].upper() in CHANNELS
    if valid:
        context["previous_reference"] = reference.model_dump()
    return context


def _choose_event(reference: str | None, events: list[Event], origin: datetime, *, for_comparison: bool):
    if not reference or not (key := slug(reference)):
        return _reply("clarify", "Indiquez le titre ou l’identifiant de l’événement.")
    if _EVENT_ID.fullmatch(reference):
        matches = [event for event in events if event.event_id == reference.upper()]
    else:
        end = to_iso(origin + timedelta(hours=fc.HORIZON))
        candidates = [event for event in events if not for_comparison or (
            event.end > to_iso(origin) and event.start <= end and event.status != "rejete"
        )]
        matches = [event for event in candidates if slug(event.title) == key]
        if not matches:
            matches = [event for event in candidates if f"_{key}_" in f"_{slug(event.title)}_"]
        if len(matches) > 1 and not for_comparison:
            future = [event for event in matches if event.end > to_iso(origin) and event.status != "rejete"]
            matches = future or matches
    if len(matches) == 1:
        return matches[0]
    if matches:
        return _reply(
            "conflict", "Plusieurs événements correspondent. Lequel voulez-vous examiner ?",
            choices=[_event(event) for event in matches[:8]],
        )
    return _reply("unavailable", "Je ne trouve pas cet événement dans le périmètre sélectionné.")


def _overlaps(events: list[Event], bank_id: str, start: datetime, end: datetime, channels: list[str]) -> dict:
    return answers.find_event_overlaps(
        [_event(event) for event in events], authorized_bank_id=bank_id, start=to_iso(start),
        end=to_iso(end), channels=channels,
    )


def _draft(db: Session, user: User, text: str, intent: provider.Intent, bank_id: str, bank_ids: list[str]) -> dict:
    extracted = intent.draft or provider.DraftFields()
    hint = answers.interpret_event_date(text)
    estimated = bool(hint["calendar_status_hint"]) or extracted.estimated_date
    start, end = _timestamp(extracted.start), _timestamp(extracted.end)
    warnings = []
    if hint["status"] == "conflict":
        warnings.append(hint["answer"])
        start = end = None
    elif hint["day_of_month"] is not None and not (
        _MONTH_IN_TEXT.search(slug(text).replace("_", "-")) or _NUMERIC_DATE.search(text)
    ):
        warnings.append(hint["answer"])
        start = end = None
    if start is not None and end is not None and end <= start:
        warnings.append("Les horaires proposés se contredisent. Indiquez une fin après le début.")
        start = end = None

    channels = list(dict.fromkeys(
        CHANNELS if "ALL" in extracted.channels else extracted.channels,
    ))
    categories = _categories(db, user)
    category = extracted.category if extracted.category in categories else None
    draft = {
        "title": extracted.title or "", "category": category, "category_label": categories.get(category),
        "start": to_iso(start), "end": to_iso(end), "channels": channels,
        "impact": extracted.impact, "description": extracted.description or "",
        "date_status": "estime" if estimated else None,
        "status": ("estime" if estimated else "propose") if user.role == validation.CENTRAL else None,
    }
    missing = [
        label for valid, label in (
            (len(draft["title"]) >= 3, "le titre"), (category, "la catégorie"),
            (start and end, "le créneau"), (channels, "les canaux"), (extracted.impact, "l’impact"),
        ) if not valid
    ]
    if missing:
        warnings.append(f"À compléter dans le formulaire — {', '.join(missing)}.")
    result = _reply("draft", "Brouillon prêt à relire dans le formulaire de déclaration.", draft=draft, warnings=warnings)
    if start and end and channels and bank_id != "ALL":
        overlap = _overlaps(_events(db, user, bank_ids), bank_id, start, end, channels)
        if overlap["status"] == "ok":
            result["overlaps"] = overlap["events"]
            result["sources"] = overlap["sources"]
    return result


def _scenario(user: User, event: Event, intent: provider.Intent, bank_id: str, events: list[Event]) -> dict:
    action = intent.scenario
    if action == "impact" and intent.impact is None:
        return _reply("clarify", "Précisez l’impact à simuler — faible, moyen ou élevé.")
    if event.source == "calendar" and (action == "approve" or (event.status == "propose" and action == "impact")):
        action = "confirm"
    if event.status == "en_attente" and action in ("impact", "confirm"):
        action = "approve"
    if action is None:
        return _reply("clarify", "Précisez le scénario à comparer — approbation, retrait, déplacement ou impact.")
    start = None
    if action == "approve":
        if event.source != "declared" or event.status != "en_attente":
            return _reply("unavailable", "Choisissez une déclaration en attente pour simuler son approbation.")
        if not validation.can_validate(user, event):
            return _reply("unavailable", "La simulation d’approbation est réservée aux validateurs de cette déclaration.")
        selected = event.bank_id
    else:
        if event.status in ("en_attente", "propose") and action == "remove":
            return _reply("no_change", "Cet événement attend une validation. Son retrait laisse la prévision de référence inchangée.",
                          sources=[_event_source(event)])
        if event.source == "calendar" and bank_id == "ALL":
            return _reply("clarify", "Sélectionnez une banque pour comparer ce scénario du calendrier.",
                          sources=[_event_source(event)])
        if action == "move":
            value = intent.start
            if value and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                value = f"{value}T{event.start.split('T', 1)[1]}"
            start = _timestamp(value)
            if start is None:
                return _reply("clarify", "Indiquez la nouvelle date de début en heure d’Alger.")
        try:
            selected, _ = calendar_scenario(
                user, event, action, bank_id if bank_id != "ALL" else None,
                to_iso(start), intent.impact,
            )
        except HTTPException:
            return _reply("unavailable", "Ce scénario est indisponible pour cet événement et votre périmètre.")

    impact = intent.impact if action in ("approve", "confirm", "impact") else None
    result = _reply(
        "scenario", "Lancez la comparaison pour afficher les deux courbes.",
        scenario={"action": action, "bank_id": selected, "start": to_iso(start),
                  "impact": impact, "event": _event(event)},
        sources=[_event_source(event)], reference={"type": "event", "id": event.event_id},
    )
    if start is not None:
        new_end = start + (parse_iso(event.end) - parse_iso(event.start))
        overlap = _overlaps([e for e in events if e.event_id != event.event_id], selected,
                            start, new_end, event.channel_list)
        if overlap["status"] == "ok":
            result["overlaps"] = overlap["events"]
            result["sources"] += overlap["sources"]
    return result


def _scenario_event(user: User, reference: str | None, events: list[Event], origin: datetime):
    if reference not in ("next_pending", "next_calendar", "next_proposed"):
        return _choose_event(reference, events, origin, for_comparison=False)

    future = [event for event in events if event.end > to_iso(origin)]
    if reference == "next_pending":
        eligible = [event for event in future if validation.can_validate(user, event)]
    else:
        statuses = ("propose",) if reference == "next_proposed" else ("confirme", "estime")
        eligible = [event for event in future if event.source == "calendar" and event.status in statuses]
    return eligible[0] if eligible else _reply("unavailable", "Aucun événement à venir de ce type dans ce périmètre.")


def _alert_query(bank_ids: list[str], channel: str):
    query = select(Alert).where(Alert.bank_id.in_(bank_ids))
    if channel != "ALL":
        query = query.where(Alert.channel == channel)
    return query


def _upcoming_alerts(query, origin: datetime, hours: int):
    return query.join(ForecastRun, ForecastRun.run_id == Alert.run_id).where(
        ForecastRun.as_of == to_iso(origin), Alert.end > to_iso(origin),
        Alert.start <= to_iso(origin + timedelta(hours=hours)),
    )


def _explain_alert(db: Session, alert: Alert | None, bank_id: str, events: list[Event]) -> dict:
    if alert is None:
        return answers.explain_alert(None, authorized_bank_id=bank_id)
    run = db.get(ForecastRun, alert.run_id)
    forecast = None if run is None else {
        "run_id": run.run_id, "bank_id": alert.bank_id, "channel": alert.channel or "ALL", "as_of": run.as_of,
        "points": [], "explanations": fc.read_explanations(db, {alert.bank_id: run.run_id}),
    }
    result = answers.explain_alert(alert_out(alert).model_dump(), authorized_bank_id=bank_id,
                                   visible_events=[_event(event) for event in events], forecast=forecast)
    if result["status"] == "ok":
        result["reference"] = {"type": "alert", "id": alert.alert_id}
    return result


def _alerts(db: Session, intent: provider.Intent, bank_id: str, bank_ids: list[str], channel: str,
            origin: datetime, events: list[Event]) -> dict:
    query = _alert_query(bank_ids, channel)
    if intent.action == "summarize_alerts":
        hours = intent.hours or 24
        rows = db.scalars(_upcoming_alerts(query, origin, hours).where(Alert.status == "nouvelle"))
        return answers.summarize_alerts(
            [alert_out(alert).model_dump() for alert in rows], authorized_bank_id=bank_id, as_of=to_iso(origin),
            hours=hours, limit=5,
        )
    if intent.alert_id:
        query = query.where(Alert.alert_id == intent.alert_id.upper())
    else:
        query = query.where(Alert.status != "remplacee").order_by(Alert.run_id.desc(), Alert.alert_id.desc())
    return _explain_alert(db, db.scalar(query.limit(1)), bank_id, events)


def _next_peak(db: Session, bank_id: str, bank_ids: list[str], channel: str,
               origin: datetime, hours: int, events: list[Event]) -> dict:
    # ALL is a search across the visible alert series. A channel spike can disappear in a sum.
    runs = fc.latest_runs(db, bank_ids, origin)
    statuses = [Alert.status == "nouvelle"]
    if runs:
        # Acknowledgment does not change the current forecast. Ignore acknowledged alerts from superseded runs.
        current = or_(*(and_(Alert.bank_id == bank, Alert.run_id == run) for bank, run in runs.items()))
        statuses.append(and_(Alert.status == "prise_en_compte", current))
    upcoming = _upcoming_alerts(_alert_query(bank_ids, channel), origin, hours)
    alert = db.scalar(upcoming.where(or_(*statuses)).order_by(Alert.start, PRIORITY_ORDER, Alert.alert_id).limit(1))
    if alert is not None:
        return _explain_alert(db, alert, bank_id, events)

    missing = [bank for bank in bank_ids if bank not in runs]
    if missing:
        windows, forecast_channels = data.preview_peak_windows(db, missing, origin)
        end = to_iso(origin + timedelta(hours=hours))
        peak = min((window for window in windows
                    if channel in ("ALL", window["channel"]) and window["start"] <= end),
                   key=lambda window: window["start"], default=None)
        if peak is not None:
            return answers.explain_calculated_peak(peak, {
                "bank_id": peak["bank_id"], "channel": peak["channel"] or "ALL", "as_of": to_iso(origin),
                "run_id": None, "calculated": True, "points": [],
            })
        if not runs and not any(channel in ("ALL", name) for name in forecast_channels):
            return _reply("unavailable", "Aucune prévision disponible pour ce périmètre.")
    return _reply("no_peak", f"Aucun pic de volume attendu pour la sélection dans les {hours} prochaines heures.")


def _deviation(db: Session, intent: provider.Intent, bank_id: str, bank_ids: list[str], channel: str,
               origin: datetime, events: list[Event]) -> dict:
    at = _timestamp(intent.at)
    replay = deviations.window_origin(origin)
    runs = calculated = item = None
    if intent.at and at is None:
        return _reply("clarify", "Indiquez la date et l’heure observées en heure d’Alger.")
    if intent.deviation_id or at is None:
        candidates = bank_ids
        if intent.deviation_id:
            match = _DEVIATION_ID.fullmatch(intent.deviation_id.upper())
            if not match or match[1] not in bank_ids or match[2] not in CHANNELS or channel not in ("ALL", match[2]):
                return _reply("unavailable", "Cet écart est indisponible pour le périmètre sélectionné.")
            candidates = [match[1]]
        items, runs, calculated = data.replay_deviations(db, candidates, replay, origin, events)
        item = max(
            (i for i in items if channel in ("ALL", i["channel"])
             and (not intent.deviation_id or i["deviation_id"] == intent.deviation_id.upper())),
            key=lambda i: i["peak_ts"], default=None,
        )
        if item is None:
            return _reply("unavailable", "Aucun écart signalé dans la dernière semaine pour ce périmètre.")
        at, bank_id, channel = parse_iso(item["peak_ts"]), item["bank_id"], item["channel"]
        bank_ids = [bank_id]
        if runs:
            runs = {bank_id: runs[bank_id]}
    else:
        at = at.replace(minute=0, second=0, microsecond=0)
        if at > origin or fc.observed(db, bank_ids, channel, to_iso(at), to_iso(at)).get(to_iso(at)) is None:
            return _reply("unavailable", "Aucune observation enregistrée pour ce périmètre à cette heure.")
        if at <= replay:
            replay = at - timedelta(hours=fc.HORIZON)

    stamp = to_iso(at)
    forecast = data.snapshot(db, bank_ids, bank_id, channel, replay, runs=runs, calculated=calculated)
    visible = {event.event_id for event in events}
    labels = [
        row for row in data.historical_labels()
        if row["bank_id"] in ("", *bank_ids) and (not row["linked_event_id"] or row["linked_event_id"] in visible)
    ]
    result = answers.explain_deviation(forecast, authorized_bank_id=bank_id, channel=channel, at=stamp,
                                      visible_events=[_event(event) for event in events], labels=labels)
    if item and result["status"] in ("ok", "no_deviation"):
        result["reference"] = {"type": "deviation", "id": item["deviation_id"]}
        result["sources"].append({**result["reference"], "bank_id": bank_id, "ts": stamp})
    return result


def _forecast_question(db: Session, user: User, intent: provider.Intent, bank_id: str, bank_ids: list[str],
                       channel: str, origin: datetime, events: list[Event]) -> dict:
    scoped_events = [_event(event) for event in events]
    at = _timestamp(intent.at)
    if intent.lead_hours is not None:
        at = origin + timedelta(hours=intent.lead_hours)
    if intent.at and at is None:
        return _reply("clarify", "Indiquez une date et une heure de prévision ou une échéance comme +24 h.")
    if at is not None:
        at = at.replace(minute=0, second=0, microsecond=0)

    action = intent.action
    event = None
    if action == "compare_event":
        event = _choose_event(intent.event_ref, events, origin, for_comparison=True)
        if isinstance(event, dict):
            return event
    if action == "watchlist" and "ALL" in (bank_id, channel):
        return _reply("clarify", "Choisissez une banque et un canal pour examiner les heures à surveiller.")

    forecast = data.snapshot(db, bank_ids, bank_id, channel, origin)
    scope = {"authorized_bank_id": bank_id, "channel": channel}
    if action == "forecast_hour":
        if at is None:
            return _reply("clarify", "À quelle date et heure, ou à quelle échéance, voulez-vous voir la prévision ?")
        return answers.explain_forecast_hour(forecast, **scope, at=to_iso(at))
    if action == "watchlist":
        rule = fc.peak_rule(list(db.scalars(select(AlertRule))), bank_id, channel)
        return answers.forecast_watchlist(forecast, {
            "pct_increase": rule.pct_increase, "min_volume": rule.min_volume, "abs_threshold": rule.abs_threshold,
        }, margins=fc.peak_margins(forecast["model"], origin), **scope)
    if action == "compare_event":
        past = [other for other in events if other.category == event.category and other.end <= to_iso(origin)]
        observed = fc.observed(db, bank_ids, channel, min(e.start for e in past), max(e.end for e in past)) if past else {}
        result = answers.compare_past_event(
            forecast, {"bank_id": bank_id, "channel": channel, "freq": "hour",
                       "points": [{"ts": ts, "value": value} for ts, value in observed.items()]},
            **scope, event_id=event.event_id, visible_events=scoped_events,
        )
        if result["status"] == "ok":
            result["reference"] = {"type": "event", "id": event.event_id}
        return result

    targets = [at] if at is not None else [origin + timedelta(hours=h) for h in (1, 24, 168)]
    available = {point["ts"] for point in forecast["points"]}
    records, effects = data.catboost_drivers(db, forecast, bank_ids, origin,
                                             [hour for hour in targets if to_iso(hour) in available])
    audience = intent.audience or ("operations" if user.role == validation.CENTRAL else user.role)
    result = answers.explain_forecast(
        forecast, **scope, at=to_iso(at), audience=audience, visible_events=scoped_events,
        metrics=data.metrics(forecast["model"]), history_span_hours=data.history_span(db, bank_ids, channel, origin),
        attributions=records,
    )
    for hour in result.get("hours", []):
        if hour["attribution"]["status"] != "ok" or not hour["yhat"]:
            continue
        hourly = effects.get(hour["ts"], {})
        for effect in hour["event_effects"]:
            if effect["event_id"] in hourly:
                effect["hour_share_pct"] = round(100 * hourly[effect["event_id"]] / hour["yhat"], 1)
    return result


@router.get("/status")
def status(_user: User = Depends(get_current_user)) -> dict:
    return {"status": provider.availability(), "provider": settings.assistant_provider, "model": provider.model_name()}


@router.post("/parse-event")
def parse_event(body: DraftIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    bank_id, bank_ids = resolve_bank_ids(user, None)
    intent = provider.interpret(body.text, _context(db, user, bank_id, "ALL"), draft_only=True)
    return _draft(db, user, body.text, intent, bank_id, bank_ids)


@router.post("/ask")
def ask(body: QuestionIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    initial_bank, _ = resolve_bank_ids(user, body.bank_id)
    context = _context(db, user, initial_bank, body.channel, body.reference)
    explicit_bank = _last_id(_BANK_ID, body.question)
    if explicit_bank is not None:
        resolve_bank_ids(user, explicit_bank)
    intent = provider.interpret(body.question, context)
    bank_id, bank_ids = resolve_bank_ids(user, explicit_bank or intent.bank_id or initial_bank)
    channel = intent.channel or body.channel
    origin = fc.check_as_of(None)
    action = intent.action
    if action == "unsupported":
        return _reply("unsupported", "Je peux expliquer les prévisions, les alertes et les écarts, préparer un brouillon "
                      "ou proposer une simulation à partir des données de la plateforme.")
    if action == "date_hint":
        return answers.interpret_event_date(body.question)
    if action == "draft_event":
        return _draft(db, user, body.question, intent, bank_id, bank_ids)

    events = _events(db, user, bank_ids)
    intent.event_ref = _last_id(_EVENT_ID, body.question) or intent.event_ref
    intent.alert_id = _last_id(_ALERT_ID, body.question) or intent.alert_id
    intent.deviation_id = _last_id(_DEVIATION_ID, body.question) or intent.deviation_id
    if action in ("explain_alert", "summarize_alerts"):
        return _alerts(db, intent, bank_id, bank_ids, channel, origin, events)
    if action == "next_peak":
        return _next_peak(db, bank_id, bank_ids, channel, origin, intent.hours or fc.HORIZON, events)
    if action == "explain_deviation":
        return _deviation(db, intent, bank_id, bank_ids, channel, origin, events)
    if action == "what_if":
        choice = _scenario_event(user, intent.event_ref, events, origin)
        return choice if isinstance(choice, dict) else _scenario(user, choice, intent, bank_id, events)
    if action == "overlaps":
        start, end = _timestamp(intent.start), _timestamp(intent.end)
        channels = intent.channels or ([channel] if channel != "ALL" else [])
        if not start or not end or end <= start or bank_id == "ALL" or not channels:
            return _reply("clarify", "Indiquez une banque, un créneau valide et les canaux à vérifier.")
        return _overlaps(events, bank_id, start, end, CHANNELS if "ALL" in channels else channels)
    return _forecast_question(db, user, intent, bank_id, bank_ids, channel, origin, events)
