"""BE-7 — pending queue, approve, reject, event history. Runs on the test DB copy (conftest.py).
Done when: approve -> audit row + new forecast run for that bank. Reject requires a comment.
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, inspect, select

from backend.app.config import settings
from backend.app.db import SessionLocal, engine
from backend.app.main import app
from backend.app.models import AuditLog, ForecastPoint, ForecastRun

if "events" not in inspect(engine).get_table_names():
    pytest.skip("database not seeded", allow_module_level=True)

client = TestClient(app)
_tokens: dict[str, str] = {}
CENTRAL, B01, B01_ADM, B02, B02_ADM = "USR_ADM_00", "USR_B01_U01", "USR_B01_ADM", "USR_B02_U01", "USR_B02_ADM"


def auth(user_id: str) -> dict:
    if user_id not in _tokens:
        r = client.post("/api/auth/login", json={"user_id": user_id, "password": settings.demo_password})
        _tokens[user_id] = r.json()["access_token"]
    return {"Authorization": f"Bearer {_tokens[user_id]}"}


def declare(user_id: str, **over) -> str:
    body = {"title": "Billetterie test", "category": "billetterie_en_ligne",
            "start": "2026-11-05T10:00:00+01:00", "end": "2026-11-05T22:00:00+01:00",
            "channels": ["ECOMMERCE", "MOBILE"], "impact": "eleve", "visibility": "soumis_validation", **over}
    r = client.post("/api/events", json=body, headers=auth(user_id))
    assert r.status_code == 201 and r.json()["status"] == "en_attente"
    return r.json()["event_id"]


def ids(resp) -> list[str]:
    return [e["event_id"] for e in resp.json()]


def history(event_id: str, user_id: str = CENTRAL) -> list[tuple]:
    rows = client.get(f"/api/events/{event_id}/history", headers=auth(user_id)).json()
    return [(a["action"], a["old_value"], a["new_value"], a["actor_user_id"]) for a in rows]


def latest_run(bank_id: str) -> str | None:
    with SessionLocal() as db:
        return db.scalar(select(func.max(ForecastPoint.run_id)).where(ForecastPoint.bank_id == bank_id))


# ---------- the demo journey ----------
def test_declare_then_central_approves_reruns_forecast():
    eid = declare(B01)

    # pending: only the central admin validates a soumis_validation event
    assert eid in ids(client.get("/api/events/pending", headers=auth(CENTRAL)))
    assert eid not in ids(client.get("/api/events/pending", headers=auth(B01_ADM)))
    assert client.get("/api/events/pending", headers=auth(B01)).status_code == 403
    # the other bank doesn't even see it
    assert client.get(f"/api/events/{eid}", headers=auth(B02)).status_code == 404
    assert client.post(f"/api/events/{eid}/approve", json={}, headers=auth(B02_ADM)).status_code == 404
    # its own bank can see it but not approve it
    assert client.post(f"/api/events/{eid}/approve", json={}, headers=auth(B01_ADM)).status_code == 403
    assert client.post(f"/api/events/{eid}/approve", json={}, headers=auth(B01)).status_code == 403
    preview_path = f"/api/events/{eid}/approval-preview"
    assert client.get(preview_path, headers=auth(B02_ADM)).status_code == 404
    assert client.get(preview_path, headers=auth(B01_ADM)).status_code == 403
    assert client.get(preview_path, headers=auth(B01)).status_code == 403

    run_before = latest_run("BNK_01")
    r = client.post(f"/api/events/{eid}/approve", json={"comment": "Vérifié avec la banque"}, headers=auth(CENTRAL))
    assert r.status_code == 200
    e = r.json()
    assert e["status"] == "approuve" and e["validated_by"] == CENTRAL and e["validated_at"].endswith("+01:00")
    assert e["can_validate"] is False

    # audit: create + approve, with the shared field name
    assert history(eid) == [("CREATE", None, "en_attente", B01), ("APPROVE", "en_attente", "approuve", CENTRAL)]
    with SessionLocal() as db:
        approve = db.scalar(select(AuditLog).where(AuditLog.entity_id == eid, AuditLog.action == "APPROVE"))
        assert approve.field_changed == "validation_status" and approve.comment == "Vérifié avec la banque"

    # a new forecast run for BNK_01, made by the approver and audited
    run_after = latest_run("BNK_01")
    assert run_after is not None and (run_before is None or run_after > run_before)
    with SessionLocal() as db:
        run = db.get(ForecastRun, run_after)
        assert run.bank_ids == "BNK_01" and run.created_by == CENTRAL
        assert db.scalar(select(AuditLog).where(AuditLog.entity_id == run_after)).action == "FORECAST_RUN"

    # now public: the other bank sees it, and it can't be decided twice
    assert client.get(f"/api/events/{eid}", headers=auth(B02)).status_code == 200
    assert client.post(f"/api/events/{eid}/approve", json={}, headers=auth(CENTRAL)).status_code == 409
    assert client.get(preview_path, headers=auth(CENTRAL)).status_code == 409
    assert eid not in ids(client.get("/api/events/pending", headers=auth(CENTRAL)))


def test_reject_requires_comment():
    eid = declare(B01)
    h = auth(CENTRAL)
    assert client.post(f"/api/events/{eid}/reject", json={}, headers=h).status_code == 422
    assert client.post(f"/api/events/{eid}/reject", json={"comment": ""}, headers=h).status_code == 422
    assert client.post(f"/api/events/{eid}/reject", json={"comment": "   "}, headers=h).status_code == 422

    r = client.post(f"/api/events/{eid}/reject", json={"comment": "Doublon d'un événement existant"}, headers=h)
    assert r.status_code == 200 and r.json()["status"] == "rejete"
    assert history(eid)[-1] == ("REJECT", "en_attente", "rejete", CENTRAL)
    # rejected = visible only to the declaring bank (+ central), never public
    assert client.get(f"/api/events/{eid}", headers=auth(B02)).status_code == 404
    assert client.get(f"/api/events/{eid}", headers=auth(B01)).status_code == 200
    assert client.post(f"/api/events/{eid}/approve", json={}, headers=h).status_code == 409


def test_org_only_is_validated_by_own_bank_admin():
    eid = declare(B01, visibility="organisation_uniquement", impact="moyen")
    assert eid in ids(client.get("/api/events/pending", headers=auth(B01_ADM)))
    assert eid not in ids(client.get("/api/events/pending", headers=auth(B02_ADM)))
    assert client.post(f"/api/events/{eid}/approve", json={}, headers=auth(B02_ADM)).status_code == 404
    r = client.post(f"/api/events/{eid}/approve", json={}, headers=auth(B01_ADM))
    assert r.status_code == 200 and r.json()["status"] == "approuve"
    # approved org-only stays private to BNK_01
    assert client.get(f"/api/events/{eid}", headers=auth(B02)).status_code == 404


def test_own_bank_admin_can_preview_and_outside_horizon_has_no_curve():
    eid = declare(B01, visibility="organisation_uniquement", impact="moyen",
                  start="2026-12-01T08:00:00+01:00", end="2026-12-01T20:00:00+01:00")
    response = client.get(f"/api/events/{eid}/approval-preview", headers=auth(B01_ADM))
    assert response.status_code == 200
    assert response.json()["window"] is None
    assert response.json()["phases"] == {}
    assert response.json()["points"] == []


def test_preview_with_historical_baseline_has_two_equal_curves(monkeypatch):
    monkeypatch.setattr(settings, "forecast_model", "baseline")
    eid = declare(B01, channels=["ECOMMERCE"])
    response = client.get(f"/api/events/{eid}/approval-preview", headers=auth(CENTRAL))
    assert response.status_code == 200
    preview = response.json()
    assert preview["fallback"]
    assert preview["channels"] == ["ECOMMERCE"]
    assert len(preview["points"]) == 168
    assert all(p["yhat"] == p["scenario_yhat"] for p in preview["points"])


def test_pending_queue_central_contains_seeded_pending():
    assert "DEC_0043" in ids(client.get("/api/events/pending", headers=auth(CENTRAL)))


def test_history_is_scoped():
    assert [a[0] for a in history("DEC_0014", B01)] == ["CREATE", "APPROVE"]  # seeded audit rows
    assert client.get("/api/events/DEC_0004/history", headers=auth(B02)).status_code == 404  # BNK_01 org-only
    assert client.get("/api/events/DEC_0004/history", headers=auth(B01)).status_code == 200


def test_calendar_events_cannot_be_approved():
    assert client.post("/api/events/CAL_0010/approve", json={}, headers=auth(CENTRAL)).status_code == 409
