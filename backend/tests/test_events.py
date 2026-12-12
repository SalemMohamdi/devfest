"""BE-6 — /events list, detail, create, patch + audit. Runs on the test DB copy (conftest.py).
Done when: a bank user declaring a `moyen` event as publie_immediatement is forced to en_attente,
and each changed field makes one audit row.
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select

from backend.app.config import settings
from backend.app.db import SessionLocal, engine
from backend.app.main import app
from backend.app.models import AuditLog

if "events" not in inspect(engine).get_table_names():
    pytest.skip("database not seeded", allow_module_level=True)

client = TestClient(app)
_tokens: dict[str, str] = {}
CENTRAL, B01, B01_U2, B01_ADM, B02 = "USR_ADM_00", "USR_B01_U01", "USR_B01_U02", "USR_B01_ADM", "USR_B02_U01"


def auth(user_id: str) -> dict:
    if user_id not in _tokens:
        r = client.post("/api/auth/login", json={"user_id": user_id, "password": settings.demo_password})
        _tokens[user_id] = r.json()["access_token"]
    return {"Authorization": f"Bearer {_tokens[user_id]}"}


def declare(user_id: str, **over) -> dict:
    body = {"title": "Campagne test", "category": "promotion_commercant",
            "start": "2026-11-20T09:00:00+01:00", "end": "2026-11-21T20:00:00+01:00",
            "channels": ["TPE", "ECOMMERCE"], "impact": "moyen", "visibility": "soumis_validation", **over}
    return client.post("/api/events", json=body, headers=auth(user_id))


def audit_rows(event_id: str) -> list[AuditLog]:
    with SessionLocal() as db:
        return list(db.scalars(select(AuditLog).where(AuditLog.entity_id == event_id).order_by(AuditLog.audit_id)))


def test_calendar_what_if_checks_event_visibility_bank_scope_and_inputs():
    shared = "/api/events/CAL_0010/what-if"
    assert client.get(shared, params={"action": "remove", "bank_id": "BNK_02"}, headers=auth(B01)).status_code == 403
    assert client.get(shared, params={"action": "move"}, headers=auth(B01)).status_code == 422
    assert client.get(shared, params={"action": "impact", "impact": "unknown"}, headers=auth(B01)).status_code == 422
    assert client.get(shared, params={"action": "confirm"}, headers=auth(B01)).status_code == 409
    assert client.get("/api/events/DEC_0014/what-if", params={"action": "remove"}, headers=auth(B02)).status_code == 403
    assert client.get("/api/events/DEC_0004/what-if", params={"action": "remove"}, headers=auth(B02)).status_code == 404
    pending_id = declare(B01).json()["event_id"]
    pending = f"/api/events/{pending_id}/what-if"
    assert client.get(pending, params={"action": "remove"}, headers=auth(CENTRAL)).status_code == 409


# ---------- create + validation rules ----------
def test_bank_user_moyen_publish_now_is_forced_to_validation():
    r = declare(B01, visibility="publie_immediatement", impact="moyen")
    assert r.status_code == 201
    e = r.json()
    assert e["event_id"] > "DEC_0050" and e["source"] == "declared"
    assert e["bank_id"] == "BNK_01"  # from the user, not the body
    assert e["status"] == "en_attente" and e["visibility"] == "soumis_validation"
    assert "validation" in e["rule_applied"]
    rows = audit_rows(e["event_id"])
    assert [(a.action, a.new_value, a.actor_user_id) for a in rows] == [("CREATE", "en_attente", B01)]


def test_bank_user_faible_publish_now_is_approved():
    e = declare(B01, visibility="publie_immediatement", impact="faible").json()
    assert e["status"] == "approuve" and e["visibility"] == "publie_immediatement"
    assert e["validated_by"] == B01 and e["can_edit"] is False


def test_client_cannot_choose_status_or_bank():
    assert declare(B01, status="approuve").status_code == 403
    e = declare(B02, bank_id="BNK_01").json()  # unknown field is ignored
    assert e["bank_id"] == "BNK_02"


def test_central_admin_creates_calendar_event():
    e = client.post("/api/events", headers=auth(CENTRAL), json={
        "title": "Jour férié test", "category": "jour_ferie_national", "start": "2026-11-25T00:00:00+01:00",
        "end": "2026-11-25T23:00:00+01:00", "channels": ["TPE", "GAB"], "impact": "eleve",
        "status": "estime", "confidence": 0.8}).json()
    assert e["event_id"] > "CAL_0106" and e["source"] == "calendar"
    assert e["status"] == "estime" and e["visibility"] == "public" and e["bank_id"] is None
    assert e["event_id"] in [x["event_id"] for x in client.get("/api/events", headers=auth(B02)).json()]


@pytest.mark.parametrize("over", [
    {"end": "2026-11-19T09:00:00+01:00"},       # end before start
    {"channels": ["FAX"]},
    {"channels": []},
    {"impact": "enorme"},
    {"category": "jour_ferie_national"},        # calendar category for a declared event
    {"visibility": "public"},
    {"start": "demain"},
])
def test_create_rejects_bad_input(over):
    assert declare(B01, **over).status_code == 422


# ---------- read + isolation ----------
def test_org_only_event_hidden_from_other_bank():
    assert client.get("/api/events/DEC_0004", headers=auth(B02)).status_code == 404
    assert client.get("/api/events/DEC_0004", headers=auth(B01)).status_code == 200
    assert client.get("/api/events/DEC_9999", headers=auth(B01)).status_code == 404  # same answer
    ids = [e["event_id"] for e in client.get("/api/events", headers=auth(B02)).json()]
    assert "DEC_0004" not in ids and "DEC_0026" in ids  # DEC_0026 = BNK_02's own org-only event
    assert "DEC_0026" not in [e["event_id"] for e in client.get("/api/events", headers=auth(B01)).json()]


def test_list_filters():
    h = auth(B01)
    nov = client.get("/api/events", params={"start": "2026-11-01T00:00:00+01:00",
                                             "end": "2026-11-30T23:00:00+01:00"}, headers=h).json()
    assert nov and all(e["end"] >= "2026-11-01" and e["start"] <= "2026-11-30T23" for e in nov)
    gab = client.get("/api/events", params={"channel": "GAB", "source": "calendar"}, headers=h).json()
    assert gab and all("GAB" in e["channels"] and e["source"] == "calendar" for e in gab)
    pending = client.get("/api/events", params={"status": "en_attente"}, headers=auth(CENTRAL)).json()
    assert "DEC_0043" in [e["event_id"] for e in pending]


# ---------- patch + audit ----------
def test_patch_one_audit_row_per_changed_field():
    eid = declare(B01).json()["event_id"]
    r = client.patch(f"/api/events/{eid}", headers=auth(B01), json={
        "impact": "eleve", "start": "2026-11-20T10:00:00+01:00", "title": "Campagne test",  # title unchanged
    })
    assert r.status_code == 200 and r.json()["impact"] == "eleve"
    rows = audit_rows(eid)[1:]  # after CREATE
    assert sorted((a.action, a.field_changed, a.old_value, a.new_value) for a in rows) == [
        ("UPDATE_DATES", "start", "2026-11-20T09:00:00+01:00", "2026-11-20T10:00:00+01:00"),
        ("UPDATE_IMPACT", "impact", "moyen", "eleve"),
    ]
    assert r.json()["status"] == "en_attente"  # editing never approves


def test_patch_permissions():
    eid = declare(B01).json()["event_id"]
    assert client.patch(f"/api/events/{eid}", headers=auth(B01_U2), json={"title": "Autre"}).status_code == 403
    assert client.patch(f"/api/events/{eid}", headers=auth(B01_ADM), json={"title": "Par l'admin"}).status_code == 200
    assert client.patch(f"/api/events/{eid}", headers=auth(B02), json={"title": "Autre banque"}).status_code == 404  # invisible
    assert client.patch(f"/api/events/{eid}", headers=auth(B01), json={"status": "approuve"}).status_code == 422
    # validated events are frozen for bank roles
    assert client.patch("/api/events/DEC_0001", headers=auth(B01), json={"title": "Changé"}).status_code == 403


def test_patch_end_before_start_422():
    eid = declare(B01).json()["event_id"]
    r = client.patch(f"/api/events/{eid}", headers=auth(B01), json={"end": "2026-11-19T00:00:00+01:00"})
    assert r.status_code == 422
