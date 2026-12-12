"""BE-11 — the real ml.predict plugged in: event effects, "si approuvé" scenario, explanations, replay.
Done when (docs/team/TASKS.md Day 2 check): BNK_01 declares → pending → central admin approves → re-run →
BNK_01 forecast rises on those hours, effect explained. BNK_02's forecast never moves.
Runs on the test DB copy (conftest.py). Skipped when FORECAST_MODEL=baseline or ml.predict has no explain().
"""
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, inspect, select

from backend.app.config import settings
from backend.app.db import SessionLocal, engine
from backend.app.main import app
from backend.app.models import Alert, AuditLog, ForecastExplanation, ForecastPoint, ForecastRun

if "events" not in inspect(engine).get_table_names():
    pytest.skip("database not seeded", allow_module_level=True)
if settings.forecast_model == "baseline":
    pytest.skip("FORECAST_MODEL=baseline: ml.predict is not called", allow_module_level=True)
mp = pytest.importorskip("ml.predict")
if not hasattr(mp, "explain"):
    pytest.skip("ml.predict has no explain() yet (before ML-7)", allow_module_level=True)

client = TestClient(app)
_tokens: dict[str, str] = {}


@pytest.fixture(autouse=True, scope="module")
def use_lightgbm():
    """These checks are about M1's LightGBM (ml.predict): pin it, whatever FORECAST_MODEL says (the CatBoost
    ensemble has its own checks in test_catboost.py)."""
    previous = settings.forecast_model
    settings.forecast_model = "lightgbm"
    yield
    settings.forecast_model = previous
CENTRAL, B01, B02, B05 = "USR_ADM_00", "USR_B01_U01", "USR_B02_U01", "USR_B05_U01"
def _free_window(bank_id: str = "BNK_01") -> tuple[str, str]:
    """A 10:00-22:00 slot inside the 168 h after AS_OF where the bank has no other declared event (pending or
    approved). The test DB is a copy of app.db, which may hold manual test events; ml.predict keeps the
    strongest declared factor per hour, so an overlapping event would hide this test's effect."""
    from sqlalchemy import select

    from backend.app.db import SessionLocal
    from backend.app.models import Event

    with SessionLocal() as db:
        taken = db.execute(select(Event.start, Event.end).where(
            Event.source == "declared", Event.bank_id == bank_id,
            Event.status.in_(["en_attente", "approuve"]))).all()
    for day in range(2, 8):
        start, end = f"2026-11-{day:02d}T10:00:00+01:00", f"2026-11-{day:02d}T22:00:00+01:00"
        if not any(s <= end and e >= start for s, e in taken):
            return start, end
    pytest.skip(f"no free day for {bank_id} in the forecast week: reseed the database")


START, END = _free_window()  # inside the 168 h after AS_OF


def auth(user_id: str) -> dict:
    if user_id not in _tokens:
        r = client.post("/api/auth/login", json={"user_id": user_id, "password": settings.demo_password})
        _tokens[user_id] = r.json()["access_token"]
    return {"Authorization": f"Bearer {_tokens[user_id]}"}


def run(user_id: str, bank_id: str | None = None) -> None:
    r = client.post("/api/forecasts/run", json={"bank_id": bank_id} if bank_id else {}, headers=auth(user_id))
    assert r.status_code == 200, r.text


def forecast(user_id: str, **params) -> dict:
    r = client.get("/api/forecasts", params={"channel": "ECOMMERCE", **params}, headers=auth(user_id))
    assert r.status_code == 200, r.text
    return r.json()


def on_event(points: list[dict], key: str = "yhat") -> float:
    return sum(p[key] for p in points if START <= p["ts"] <= END)


def declare(title: str, *, user_id: str = B01, **overrides) -> str:
    body = {"title": title, "category": "billetterie_en_ligne", "start": START, "end": END,
            "channels": ["ECOMMERCE"], "impact": "eleve", "visibility": "soumis_validation", **overrides}
    r = client.post("/api/events", json=body, headers=auth(user_id))
    assert r.status_code == 201 and r.json()["status"] == "en_attente"
    return r.json()["event_id"]


def saved_state():
    with SessionLocal() as db:
        counts = tuple(db.scalar(select(func.count()).select_from(table)) for table in (
            AuditLog, ForecastExplanation, ForecastPoint, ForecastRun,
        ))
        alerts = db.execute(select(Alert.alert_id, Alert.status).order_by(Alert.alert_id)).all()
    return counts, alerts


def test_declare_scenario_approve_then_explained():
    run(CENTRAL, "BNK_01")
    run(CENTRAL, "BNK_02")  # fresh runs with today's model, so "before" and "after" come from the same engine
    before = forecast(B01)
    b02_before = forecast(B02)
    event_id = declare("Billetterie en ligne test BE-11")

    # pending: the main forecast does not move, only the "si approuvé" curve (scenario_yhat) does
    run(CENTRAL, "BNK_01")
    pending = forecast(B01, scenario="true")
    assert on_event(pending["points"]) == pytest.approx(on_event(before["points"]), rel=1e-6)
    assert on_event(pending["points"], "scenario_yhat") > on_event(pending["points"]) * 1.2
    assert event_id in [x["event_id"] for x in pending["explanations"]]  # listed as a scenario effect
    plain = forecast(B01)
    assert all(p["scenario_yhat"] is None for p in plain["points"])  # scenario only when asked
    assert event_id not in [x["event_id"] for x in plain["explanations"]]

    # approve -> the server re-runs BNK_01 -> the forecast rises on the event hours, and the effect is explained
    assert client.post(f"/api/events/{event_id}/approve", json={}, headers=auth(CENTRAL)).status_code == 200
    after = forecast(B01)
    assert on_event(after["points"]) > on_event(before["points"]) * 1.2
    outside = [p for p in after["points"] if not START <= p["ts"] <= END]
    ref = {p["ts"]: p["yhat"] for p in before["points"]}
    assert all(p["yhat"] == pytest.approx(ref[p["ts"]], rel=1e-6) for p in outside)  # other hours unchanged
    x = next(x for x in after["explanations"] if x["event_id"] == event_id)
    assert x["bank_id"] == "BNK_01" and x["status"] == "approuve" and x["effect_pct"] > 20
    assert x["effect_lo_pct"] is not None and x["effect_lo_pct"] <= x["effect_pct"] <= x["effect_hi_pct"]
    assert x["note"] == "Effet estimé, pas une certitude"

    # BNK_02: same numbers as before, and BNK_01's declared event is never in its explanations
    run(CENTRAL, "BNK_02")
    b02_after = forecast(B02)
    assert [p["yhat"] for p in b02_after["points"]] == [p["yhat"] for p in b02_before["points"]]
    assert event_id not in [x["event_id"] for x in b02_after["explanations"]]


def test_rejected_event_never_counts():
    run(CENTRAL, "BNK_01")
    before = forecast(B01)
    event_id = declare("Billetterie rejetée BE-11")
    assert client.post(f"/api/events/{event_id}/reject", json={"comment": "test"}, headers=auth(CENTRAL)).status_code == 200
    run(CENTRAL, "BNK_01")
    after = forecast(B01, scenario="true")
    assert event_id not in [x["event_id"] for x in after["explanations"]]
    assert on_event(after["points"]) <= on_event(before["points"]) * 1.0001  # the rejected uplift is not there


def test_model_label_is_what_really_ran():
    """The run's model is ml.predict's own label for that date: never a LightGBM name if no booster loaded."""
    data = forecast(B01)
    assert data["model"] == mp.model_label(pd.Timestamp(settings.as_of))


def test_calendar_events_are_explained():
    """With the LightGBM boosters, shared calendar events (confirme / estime) also get an estimated effect."""
    _, models, _, _ = mp._artifacts_with_source(pd.Timestamp(settings.as_of))
    if not models:
        pytest.skip("no LightGBM booster on this machine: calendar effects come from the model")
    run(CENTRAL, "BNK_01")
    data = client.get("/api/forecasts", params={"channel": "ALL"}, headers=auth(B01)).json()
    assert any(x["event_id"].startswith("CAL_") for x in data["explanations"])


def test_replay_stays_point_in_time():
    """A replay run (earlier as_of) shows the observed values and only uses events known at that time:
    events created in the app today are not used for 2026-10-25."""
    data = forecast(B01, as_of="2026-10-25T23:00:00+01:00", horizon=24)
    assert len(data["points"]) == 24
    assert any(p["observed"] is not None for p in data["points"])
    assert all(x["event_id"].startswith("CAL_") or x["event_id"] <= "DEC_0050" for x in data["explanations"])


def test_approval_preview_matches_approval_with_overlapping_events():
    start, end = _free_window()
    overlap = f"{start[:10]}T17:00:00+01:00"
    maintenance = "maintenance_ou_incident_planifie"
    headers = auth(CENTRAL)
    approved_id = declare("Maintenance déjà approuvée", category=maintenance, start=overlap, end=end)
    assert client.post(f"/api/events/{approved_id}/approve", headers=headers).status_code == 200
    before = forecast(B01)

    pending_id = declare("Autre maintenance en attente", category=maintenance, start=start, end=end)
    event_id = declare("Billetterie à simuler", start=start, end=end)
    event_path = f"/api/events/{event_id}"

    state = saved_state()
    event = client.get(event_path, headers=headers).json()
    response = client.get(f"{event_path}/approval-preview", headers=headers)
    assert response.status_code == 200, response.text
    preview = response.json()
    assert preview["bank_id"] == "BNK_01"
    assert preview["channels"] == ["ECOMMERCE"]
    assert preview["window"] == [start, end]
    assert not preview["fallback"]
    assert saved_state() == state
    assert client.get(event_path, headers=headers).json() == event

    points = preview["points"]
    assert [(p["ts"], p["yhat"]) for p in points] == [(p["ts"], p["yhat"]) for p in before["points"]]
    assert any(p["scenario_yhat"] > p["yhat"] for p in points if start <= p["ts"] < overlap)
    assert all(p["scenario_yhat"] == p["yhat"] for p in points if not start <= p["ts"] < overlap)

    assert client.post(f"{event_path}/approve", headers=headers).status_code == 200
    after = forecast(B01)["points"]
    assert [(p["ts"], p["scenario_yhat"]) for p in points] == [(p["ts"], p["yhat"]) for p in after]
    assert client.get(f"/api/events/{pending_id}", headers=headers).json()["status"] == "en_attente"


@pytest.mark.parametrize("category,start,end,phase,first,last,direction", [
    ("campagne_de_souscription", "2026-11-08T04:00:00+01:00", "2026-11-08T22:00:00+01:00", "before",
     "2026-11-07T16:00:00+01:00", "2026-11-07T23:00:00+01:00", 1),
    ("maintenance_ou_incident_planifie", "2026-10-31T19:00:00+01:00", "2026-10-31T22:00:00+01:00", "after",
     "2026-11-01T00:00:00+01:00", "2026-11-01T10:00:00+01:00", -1),
])
def test_preview_includes_phase_effects_when_event_dates_are_outside_horizon(
    category, start, end, phase, first, last, direction,
):
    # Other model tests approve BNK_01 declarations at both ends of the forecast week.
    headers = auth(CENTRAL)
    event_id = declare("Événement hors horizon", user_id=B05, category=category, start=start, end=end)
    path = f"/api/events/{event_id}"
    response = client.get(f"{path}/approval-preview", headers=headers)
    assert response.status_code == 200, response.text
    preview = response.json()
    assert preview["window"] is None
    assert preview["phases"] == {phase: [first, last]}
    points = preview["points"]
    assert len(points) == 168
    assert all((p["scenario_yhat"] - p["yhat"]) * direction > 0 for p in points if first <= p["ts"] <= last)
    assert all(p["scenario_yhat"] == p["yhat"] for p in points if not first <= p["ts"] <= last)

    assert client.post(f"{path}/approve", headers=headers).status_code == 200
    after = forecast(B05)
    assert [(p["ts"], p["scenario_yhat"]) for p in points] == [(p["ts"], p["yhat"]) for p in after["points"]]
    assert event_id in [effect["event_id"] for effect in after["explanations"]]


def test_calendar_what_if_removes_and_moves_only_the_selected_approved_event(monkeypatch):
    # Check the served volumes across three runs without recomputing the separate per-event explanations.
    monkeypatch.setattr(mp, "explain", lambda **kwargs: [])
    start, end = _free_window("BNK_05")
    headers = auth(CENTRAL)
    run(CENTRAL, "BNK_05")
    without = forecast(B05)["points"]
    event_id = declare("Billetterie à déplacer", user_id=B05, start=start, end=end)
    path = f"/api/events/{event_id}"
    assert client.post(f"{path}/approve", headers=headers).status_code == 200
    current = forecast(B05)["points"]
    assert any(p["yhat"] != q["yhat"] for p, q in zip(current, without, strict=True))
    event = client.get(path, headers=headers).json()
    state = saved_state()

    removed = client.get(f"{path}/what-if", params={"action": "remove"}, headers=auth(B05))
    assert removed.status_code == 200, removed.text
    removed = removed.json()
    assert removed["bank_id"] == "BNK_05"
    assert removed["channels"] == ["ECOMMERCE"]
    assert removed["scenario_period"] is None
    assert [(p["ts"], p["yhat"]) for p in removed["points"]] == [(p["ts"], p["yhat"]) for p in current]
    assert [(p["ts"], p["scenario_yhat"]) for p in removed["points"]] == [(p["ts"], p["yhat"]) for p in without]

    new_start, new_end = _free_window("BNK_05")
    moved = client.get(f"{path}/what-if", params={"action": "move", "start": new_start}, headers=headers)
    assert moved.status_code == 200, moved.text
    moved = moved.json()
    assert moved["scenario_period"] == [new_start, new_end]
    assert saved_state() == state
    assert client.get(path, headers=headers).json() == event

    assert client.patch(path, json={"start": new_start, "end": new_end}, headers=headers).status_code == 200
    run(CENTRAL, "BNK_05")
    after = forecast(B05)["points"]
    assert [(p["ts"], p["scenario_yhat"]) for p in moved["points"]] == [(p["ts"], p["yhat"]) for p in after]


@pytest.mark.parametrize("event_id,params", [
    ("CAL_0010", {"action": "impact", "impact": "eleve"}),
    ("CAL_0073", {"action": "confirm"}),
])
def test_shared_calendar_what_if_uses_the_event_features(event_id, params):
    res = client.get(f"/api/events/{event_id}/what-if", params={"bank_id": "BNK_01", **params}, headers=auth(CENTRAL))
    assert res.status_code == 200, res.text
    result = res.json()
    assert len(result["points"]) == 168 and not result["fallback"]
    assert any(p["scenario_yhat"] != p["yhat"] for p in result["points"])
