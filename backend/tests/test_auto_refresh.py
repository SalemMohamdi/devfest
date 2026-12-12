"""Automatic forecast refresh: nobody has to press "Générer la prévision".
- every event change (declare, edit, approve, reject) re-runs the forecast of the banks it affects,
  right after the response (background task; TestClient runs it before returning);
- an alert-rule change re-runs every bank (peaks and alerts depend on the rules);
- safety net: GET /forecasts recomputes a bank whose run is older than a change, and reuses it otherwise.
Runs on the throwaway test database (conftest.py).
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select

from backend.app.config import settings
from backend.app.db import SessionLocal, engine
from backend.app.main import app
from backend.app.models import AuditLog, Event
from backend.app.services import forecasting as fc
from backend.app.timeutil import now, to_iso

if "events" not in inspect(engine).get_table_names():
    pytest.skip("database not seeded", allow_module_level=True)

client = TestClient(app)
_tokens: dict[str, str] = {}
CENTRAL, B01, B02 = "USR_ADM_00", "USR_B01_U01", "USR_B02_U01"
ALL_BANKS = ["BNK_01", "BNK_02", "BNK_03", "BNK_04", "BNK_05"]


def auth(user_id: str) -> dict:
    if user_id not in _tokens:
        r = client.post("/api/auth/login", json={"user_id": user_id, "password": settings.demo_password})
        _tokens[user_id] = r.json()["access_token"]
    return {"Authorization": f"Bearer {_tokens[user_id]}"}


def latest() -> dict[str, str]:
    """Latest run id per bank at the demo clock (every bank gets one first if needed)."""
    client.get("/api/forecasts", params={"bank_id": "ALL"}, headers=auth(CENTRAL))
    with SessionLocal() as db:
        return fc.latest_runs(db, ALL_BANKS, fc.check_as_of(None))


def declare(user_id: str, **over) -> dict:
    body = {"title": "Billetterie auto-refresh", "category": "billetterie_en_ligne",
            "start": "2026-11-06T10:00:00+01:00", "end": "2026-11-06T22:00:00+01:00",
            "channels": ["ECOMMERCE"], "impact": "eleve", "visibility": "soumis_validation", **over}
    r = client.post("/api/events", json=body, headers=auth(user_id))
    assert r.status_code == 201, r.text
    return r.json()


def auto_comment(run_id: str) -> str:
    with SessionLocal() as db:
        return db.scalar(select(AuditLog.comment).where(AuditLog.entity_id == run_id, AuditLog.action == "FORECAST_RUN"))


def test_declare_and_reject_rerun_only_the_declaring_bank():
    before = latest()
    e = declare(B01)
    after = latest()
    assert after["BNK_01"] > before["BNK_01"], "declaring must re-run BNK_01 (its 'si approuvé' curve changes)"
    assert after["BNK_02"] == before["BNK_02"], "another bank's forecast must not be touched"
    assert f"auto ({e['event_id']} : CREATE)" in auto_comment(after["BNK_01"])

    r = client.post(f"/api/events/{e['event_id']}/reject", json={"comment": "doublon"}, headers=auth(CENTRAL))
    assert r.status_code == 200
    again = latest()
    assert again["BNK_01"] > after["BNK_01"]
    assert f"auto ({e['event_id']} : REJECT)" in auto_comment(again["BNK_01"])


def test_edit_reruns_the_bank():
    e = declare(B01)
    before = latest()
    r = client.patch(f"/api/events/{e['event_id']}", json={"impact": "moyen"}, headers=auth(B01))
    assert r.status_code == 200
    assert latest()["BNK_01"] > before["BNK_01"]


def free_day() -> tuple[str, str]:
    """A day of the forecast week with no other pending/approved BNK_01 event: ml.predict keeps the strongest
    declared factor per hour (docs/bugs.md NOTE-01/NOTE-02), so an overlapping event would hide this one's effect."""
    with SessionLocal() as db:
        taken = db.execute(select(Event.start, Event.end).where(
            Event.source == "declared", Event.bank_id == "BNK_01",
            Event.status.in_(["en_attente", "approuve"]))).all()
    for day in range(1, 8):
        start, end = f"2026-11-{day:02d}T10:00:00+01:00", f"2026-11-{day:02d}T22:00:00+01:00"
        if not any(s <= end and e >= start for s, e in taken):
            return start, end
    pytest.skip("no free day for BNK_01 in the forecast week")


def test_approve_reruns_the_bank_and_forecast_counts_the_event():
    start, end = free_day()
    e = declare(B01, start=start, end=end)
    before = latest()
    r = client.post(f"/api/events/{e['event_id']}/approve", json={}, headers=auth(CENTRAL))
    assert r.status_code == 200
    after = latest()
    assert after["BNK_01"] > before["BNK_01"] and after["BNK_02"] == before["BNK_02"]
    f = client.get("/api/forecasts", headers=auth(B01)).json()
    assert f["run_id"] == after["BNK_01"]
    assert any(x["event_id"] == e["event_id"] for x in f["explanations"]), "the approved event is in the new run"


def test_calendar_event_reruns_every_bank():
    before = latest()
    r = client.post("/api/events", headers=auth(CENTRAL), json={
        "title": "Journée test calendrier", "category": "jour_ferie_national",
        "start": "2026-11-04T00:00:00+01:00", "end": "2026-11-04T23:00:00+01:00",
        "channels": ["TPE", "GAB"], "impact": "moyen", "status": "estime", "confidence": 0.7})
    assert r.status_code == 201, r.text
    after = latest()
    assert all(after[b] > before[b] for b in ALL_BANKS), "a calendar event affects every bank"


def test_alert_rule_change_reruns_every_bank():
    rules = client.get("/api/admin/alert-rules", headers=auth(CENTRAL)).json()
    before = latest()
    changed = [{**r, "pct_increase": 25} if r["bank_id"] is None and r["channel"] is None else r for r in rules]
    try:
        assert client.put("/api/admin/alert-rules", json=changed, headers=auth(CENTRAL)).status_code == 200
        after = latest()
        assert all(after[b] > before[b] for b in ALL_BANKS)
    finally:
        client.put("/api/admin/alert-rules", json=rules, headers=auth(CENTRAL))


def test_get_reuses_a_fresh_run_and_recomputes_a_stale_one():
    first = latest()
    assert latest() == first, "nothing changed: the stored runs are reused, no new run"
    # A change the background refresh didn't see (e.g. made directly in the database): the next view recomputes.
    with SessionLocal() as db:
        ev = db.scalars(select(Event).where(Event.source == "declared", Event.bank_id == "BNK_02")).first()
        ev.updated_at = to_iso(now())
        db.commit()
    f = client.get("/api/forecasts", headers=auth(B02)).json()
    assert f["run_id"] > first["BNK_02"]
    assert "données modifiées" in auto_comment(f["run_id"])
    assert latest()["BNK_01"] == first["BNK_01"], "only the stale bank is recomputed"
