"""BE-11 — event effects, "si approuvé" scenario, explanations and replay through the forecast API.
BNK_01 declares an event, the central admin approves it, and the new run explains its effect.
The BNK_02 forecast stays scoped to BNK_02.
Runs on the test DB copy (conftest.py). Skipped when FORECAST_MODEL=baseline or ml.predict has no explain().
"""
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect

from backend.app.config import settings
from backend.app.db import engine
from backend.app.main import app
from ml.stage6 import MODEL_VERSION as STAGE6_MODEL

if "events" not in inspect(engine).get_table_names():
    pytest.skip("database not seeded", allow_module_level=True)
if settings.forecast_model == "baseline":
    pytest.skip("FORECAST_MODEL=baseline: ml.predict is not called", allow_module_level=True)
mp = pytest.importorskip("ml.predict")
if not hasattr(mp, "explain"):
    pytest.skip("ml.predict has no explain() yet (before ML-7)", allow_module_level=True)

USING_STAGE6 = settings.forecast_model == "stage6"
client = TestClient(app)
_tokens: dict[str, str] = {}
CENTRAL, B01, B02 = "USR_ADM_00", "USR_B01_U01", "USR_B02_U01"
def _free_window() -> tuple[str, str]:
    """A 10:00-22:00 slot inside the 168 h after AS_OF where BNK_01 has no other declared event (pending or
    approved). The test DB is a copy of app.db, which may hold manual test events; ml.predict keeps the
    strongest declared factor per hour, so an overlapping event would hide this test's effect."""
    from sqlalchemy import select

    from backend.app.db import SessionLocal
    from backend.app.models import Event

    with SessionLocal() as db:
        taken = db.execute(select(Event.start, Event.end).where(
            Event.source == "declared", Event.bank_id == "BNK_01",
            Event.status.in_(["en_attente", "approuve"]))).all()
    for day in range(2, 8):
        start, end = f"2026-11-{day:02d}T10:00:00+01:00", f"2026-11-{day:02d}T22:00:00+01:00"
        if not any(s <= end and e >= start for s, e in taken):
            return start, end
    pytest.skip("no free day for BNK_01 in the forecast week: reseed the database")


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


def declare(title: str) -> str:
    body = {"title": title, "category": "billetterie_en_ligne", "start": START, "end": END,
            "channels": ["ECOMMERCE"], "impact": "eleve", "visibility": "soumis_validation"}
    r = client.post("/api/events", json=body, headers=auth(B01))
    assert r.status_code == 201 and r.json()["status"] == "en_attente"
    return r.json()["event_id"]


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
    preview = on_event(pending["points"], "scenario_yhat")
    if USING_STAGE6:
        assert preview != pytest.approx(on_event(pending["points"]))
    else:
        assert preview > on_event(pending["points"]) * 1.2
    assert event_id in [x["event_id"] for x in pending["explanations"]]  # listed as a scenario effect
    plain = forecast(B01)
    assert all(p["scenario_yhat"] is None for p in plain["points"])  # scenario only when asked
    assert event_id not in [x["event_id"] for x in plain["explanations"]]

    # Approval publishes the model response for this bank, with an estimated effect.
    assert client.post(f"/api/events/{event_id}/approve", json={}, headers=auth(CENTRAL)).status_code == 200
    after = forecast(B01)
    if USING_STAGE6:
        assert on_event(after["points"]) == pytest.approx(preview)
    else:
        assert on_event(after["points"]) > on_event(before["points"]) * 1.2
        outside = [p for p in after["points"] if not START <= p["ts"] <= END]
        ref = {p["ts"]: p["yhat"] for p in before["points"]}
        assert all(p["yhat"] == pytest.approx(ref[p["ts"]], rel=1e-6) for p in outside)
    x = next(x for x in after["explanations"] if x["event_id"] == event_id)
    assert x["bank_id"] == "BNK_01" and x["status"] == "approuve"
    if not USING_STAGE6:
        assert x["effect_pct"] > 20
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
    expected = STAGE6_MODEL if USING_STAGE6 else mp.model_label(pd.Timestamp(settings.as_of))
    assert forecast(B01)["model"] == expected


@pytest.mark.skipif(not USING_STAGE6, reason="requires the Stage 6 release")
def test_stage6_ignores_a_newer_legacy_run(monkeypatch):
    stage6_run = forecast(B01)["run_id"]
    monkeypatch.setattr(settings, "forecast_model", "baseline")
    run(CENTRAL, "BNK_01")
    assert forecast(B01)["run_id"] > stage6_run
    monkeypatch.setattr(settings, "forecast_model", "stage6")
    assert forecast(B01)["run_id"] == stage6_run


def test_calendar_events_are_explained():
    """With a trained model, shared calendar events also get an estimated effect."""
    if not USING_STAGE6:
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
