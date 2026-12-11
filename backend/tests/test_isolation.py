"""Bank isolation, roles and validation control (CLAUDE.md §7.5–7.8) — BE-10 / DO-6 with M4.

The `# [check N]` tags refer to docs/security_checklist.md. Automated here: 1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12.
Check 10 (traceability) -> test_audit.py + test_events.py + test_alerts.py. Check 13 (wording) ->
test_alert_wording.py. Check 14 (AI assistant) -> only if it is built (P3).
Runs on the throwaway test DB copy (conftest.py). Skipped if the DB is not seeded.
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select

from backend.app.config import settings
from backend.app.db import SessionLocal, engine
from backend.app.main import app
from backend.app.models import Event, User
from backend.app.models import TransactionHourly as Tx
from backend.app.scope import can_see_event
from backend.app.services.forecasting import _counting_events

if "transactions_hourly" not in inspect(engine).get_table_names():
    pytest.skip("database not seeded", allow_module_level=True)

client = TestClient(app)
_tokens: dict[str, str] = {}


def auth(user_id: str) -> dict:
    if user_id not in _tokens:
        r = client.post("/api/auth/login", json={"user_id": user_id, "password": settings.demo_password})
        _tokens[user_id] = r.json()["access_token"]
    return {"Authorization": f"Bearer {_tokens[user_id]}"}


CENTRAL, B01, B02 = "USR_ADM_00", "USR_B01_U01", "USR_B02_U01"
B01_ADM, B02_ADM = "USR_B01_ADM", "USR_B02_ADM"
WEEK = {"start": "2026-10-25T00:00:00+01:00", "end": "2026-10-31T23:00:00+01:00"}


# ---------- every route needs a token ----------
@pytest.mark.parametrize("path", ["/api/meta", "/api/banks", "/api/history"])
def test_routes_need_login(path):
    assert client.get(path).status_code == 401


# ---------- /banks ----------
def test_banks_scoped():
    assert [b["bank_id"] for b in client.get("/api/banks", headers=auth(B02)).json()] == ["BNK_02"]
    central = client.get("/api/banks", headers=auth(CENTRAL)).json()
    assert [b["bank_id"] for b in central] == ["BNK_01", "BNK_02", "BNK_03", "BNK_04", "BNK_05"]
    bnk02 = central[1]
    assert bnk02["launches"]["MOBILE"] == "2025-05-15T00:00:00+01:00"


def test_meta():
    m = client.get("/api/meta", headers=auth(B01)).json()
    assert m["as_of"].endswith("+01:00")
    assert m["channels"] == ["TPE", "GAB", "ECOMMERCE", "MOBILE", "GUICHET"]
    assert m["horizons"] == ["1h", "24h", "168h"]
    assert len(m["categories"]) >= 16  # 16 seeded (+ any created by the admin tests)
    assert {"ramadan", "billetterie_en_ligne", "tranche_aadl"} <= {c["code"] for c in m["categories"]}
    assert all(c["code"].isascii() for c in m["categories"])


# ---------- /history ----------
def test_other_bank_history_403():
    r = client.get("/api/history", params={"bank_id": "BNK_01"}, headers=auth(B02))
    assert r.status_code == 403


def test_consolidated_total_central_only():
    assert client.get("/api/history", params={"bank_id": "ALL"}, headers=auth(B01)).status_code == 403


def test_bank_user_defaults_to_own_bank():
    r = client.get("/api/history", params=WEEK, headers=auth(B02))
    assert r.status_code == 200
    assert r.json()["bank_id"] == "BNK_02"
    assert len(r.json()["points"]) == 7 * 24


def test_central_admin_gets_consolidated_total():
    """Consolidated total = sum of the 5 banks, hour by hour."""
    h = auth(CENTRAL)
    total = client.get("/api/history", params=WEEK, headers=h).json()
    assert total["bank_id"] == "ALL" and total["channel"] == "ALL"
    per_bank = [
        {p["ts"]: p["value"] for p in client.get("/api/history", params={**WEEK, "bank_id": b}, headers=h).json()["points"]}
        for b in ["BNK_01", "BNK_02", "BNK_03", "BNK_04", "BNK_05"]
    ]
    for p in total["points"]:
        parts = [bank[p["ts"]] for bank in per_bank]
        expected = None if any(v is None for v in parts) else sum(parts)
        assert p["value"] == pytest.approx(expected)


def test_history_timestamps_and_daily():
    h = auth(B01)
    hourly = client.get("/api/history", params={**WEEK, "channel": "GAB"}, headers=h).json()["points"]
    assert all(p["ts"].endswith("+01:00") and len(p["ts"]) == 25 for p in hourly)
    daily = client.get("/api/history", params={**WEEK, "channel": "GAB", "freq": "day"}, headers=h).json()["points"]
    assert len(daily) == 7
    assert daily[0]["ts"] == "2026-10-25T00:00:00+01:00"
    assert daily[0]["value"] == pytest.approx(sum(p["value"] for p in hourly[:24]))


def test_feed_gap_is_null_not_zero():
    """BNK_x feed gaps (all channels missing) come back as null."""
    with SessionLocal() as db:
        gap = db.execute(select(Tx.bank_id, Tx.ts).where(Tx.tx_count.is_(None)).limit(1)).one()
    user = {"BNK_01": B01, "BNK_02": B02}.get(gap.bank_id, CENTRAL)
    r = client.get("/api/history", params={"bank_id": gap.bank_id, "start": gap.ts, "end": gap.ts}, headers=auth(user))
    assert r.json()["points"] == [{"ts": gap.ts, "value": None}]


def test_no_history_before_channel_launch():
    r = client.get("/api/history", params={"bank_id": "BNK_02", "channel": "MOBILE",
                                          "start": "2025-05-01T00:00:00+01:00", "end": "2025-05-31T23:00:00+01:00"},
                   headers=auth(B02))
    assert min(p["ts"] for p in r.json()["points"]) >= "2025-05-15T00:00:00+01:00"


def test_bad_params():
    h = auth(B01)
    assert client.get("/api/history", params={"start": "not-a-date"}, headers=h).status_code == 422
    assert client.get("/api/history", params={"channel": "FAX"}, headers=h).status_code == 422
    assert client.get("/api/history", params={"start": WEEK["end"], "end": WEEK["start"]}, headers=h).status_code == 400


# ---------- can_see_event ----------
@pytest.mark.parametrize("user_id,event_id,visible", [
    (B02, "DEC_0004", False),     # BNK_01 org-only -> hidden from BNK_02
    (B01, "DEC_0004", True),      # own bank
    (CENTRAL, "DEC_0004", True),  # central sees all (UI marks "confidentiel")
    (B02, "DEC_0001", True),      # BNK_01 approved public event
    (B02, "DEC_0008", False),     # BNK_01 rejected -> declaring bank only
    (B01, "DEC_0043", False),     # BNK_04 pending -> declaring bank + validators
    (CENTRAL, "DEC_0043", True),
])
def test_can_see_event(user_id, event_id, visible):
    with SessionLocal() as db:
        assert can_see_event(db.get(User, user_id), db.get(Event, event_id)) is visible


def test_calendar_events_visible_to_all():
    with SessionLocal() as db:
        cal = db.scalars(select(Event).where(Event.source == "calendar")).all()
        user = db.get(User, B02)
        assert cal and all(can_see_event(user, e) for e in cal)



# =============================================================== security checklist (docs/security_checklist.md)
PUBLIC = {"/api/health", "/api/auth/login", "/api/auth/demo-accounts"}


def _api_routes():
    """Every API route, from the OpenAPI spec (app.routes hides routes of included routers in this FastAPI)."""
    for path, ops in app.openapi()["paths"].items():
        if path.startswith("/api/") and path not in PUBLIC:
            for m in sorted(ops):
                yield m.upper(), path.replace("{event_id}", "DEC_0001").replace("{alert_id}", "ALR_0001") \
                    .replace("{user_id}", "USR_B01_U01")


def test_route_list_is_not_empty():
    assert len(list(_api_routes())) >= 25


@pytest.mark.parametrize("method,path", list(_api_routes()))
def test_check12_every_route_needs_a_valid_token(method, path):  # [check 12]
    for headers in ({}, {"Authorization": "Bearer abc"}):
        r = client.request(method, path, headers=headers, json={})
        assert r.status_code == 401, (method, path, headers, r.status_code)


def test_check1_three_roles_have_different_rights():  # [check 1]
    assert client.get("/api/admin/users", headers=auth(CENTRAL)).status_code == 200
    assert client.get("/api/audit", headers=auth(CENTRAL)).status_code == 200
    assert client.get("/api/events/pending", headers=auth(CENTRAL)).status_code == 200
    # bank admin: own audit + own validation queue, no admin
    assert client.get("/api/admin/users", headers=auth(B01_ADM)).status_code == 403
    assert client.get("/api/audit", headers=auth(B01_ADM)).status_code == 200
    assert client.get("/api/events/pending", headers=auth(B01_ADM)).status_code == 200
    # bank user: none of them
    for path in ("/api/admin/users", "/api/audit", "/api/events/pending"):
        assert client.get(path, headers=auth(B01)).status_code == 403
    assert [b["bank_id"] for b in client.get("/api/banks", headers=auth(B01_ADM)).json()] == ["BNK_01"]


@pytest.mark.parametrize("path", ["/api/forecasts", "/api/forecasts/summary", "/api/history", "/api/alerts"])
def test_check2_no_other_bank_data(path):  # [check 2]
    assert client.get(path, params={"bank_id": "BNK_01"}, headers=auth(B02)).status_code == 403
    assert client.get(path, params={"bank_id": "ALL"}, headers=auth(B02)).status_code == 403
    assert client.post("/api/forecasts/run", json={"bank_id": "BNK_01"}, headers=auth(B02)).status_code == 403


def test_check3_no_bank_id_means_own_bank():  # [check 3]
    f = client.get("/api/forecasts", params={"horizon": 24}, headers=auth(B02)).json()
    assert f["bank_id"] == "BNK_02" and f["capacity_tx_per_hour"] == 12400
    assert client.get("/api/forecasts/summary", headers=auth(B02)).json()["bank_id"] == "BNK_02"
    assert all(a["bank_id"] == "BNK_02" for a in client.get("/api/alerts", headers=auth(B02)).json())


def test_check4_other_bank_org_only_event_is_invisible():  # [check 4]
    h = auth(B01)
    nov = {"start": "2026-11-01T00:00:00+01:00", "end": "2026-11-30T23:00:00+01:00"}
    assert "DEC_0026" not in [e["event_id"] for e in client.get("/api/events", params=nov, headers=h).json()]
    assert "DEC_0026" not in [e["event_id"] for e in client.get("/api/events", headers=h).json()]
    for path in ("/api/events/DEC_0026", "/api/events/DEC_0026/history"):
        r = client.get(path, headers=h)
        assert r.status_code == 404 and r.json() == {"detail": "Event not found"}  # same as a missing id
    assert client.get("/api/events/DEC_9999", headers=h).json() == {"detail": "Event not found"}
    assert client.patch("/api/events/DEC_0026", json={"title": "Essai"}, headers=h).status_code == 404
    assert client.post("/api/events/DEC_0026/approve", json={}, headers=h).status_code == 404
    assert client.get("/api/events", params={"bank_id": "BNK_02", "status": "approuve"}, headers=h).status_code == 200


def test_check5_own_org_only_event_is_visible():  # [check 5]
    e = client.get("/api/events/DEC_0004", headers=auth(B01)).json()
    assert e["bank_id"] == "BNK_01" and e["visibility"] == "organisation_uniquement"
    assert client.get("/api/events/DEC_0004", headers=auth(CENTRAL)).status_code == 200  # central: all


def test_check6_forecast_numbers_only_use_events_the_bank_may_use():  # [check 6]
    """The forecast of bank X is fed only with: calendar confirme/estime + X's own approved declared events."""
    with SessionLocal() as db:
        b01 = {e.event_id for e in _counting_events(db, "BNK_01")}
        b02 = {e.event_id for e in _counting_events(db, "BNK_02")}
        assert "DEC_0026" in b02 and "DEC_0026" not in b01  # BNK_02 org-only
        assert "DEC_0004" in b01 and "DEC_0004" not in b02  # BNK_01 org-only
        assert "DEC_0027" not in b01  # even a PUBLIC approved event of BNK_02 only affects BNK_02's series
        for bank in ("BNK_01", "BNK_02"):
            for e in _counting_events(db, bank):
                assert e.source == "calendar" or e.bank_id == bank


def test_check7_declared_high_impact_does_not_change_forecast_without_control():  # [check 7]
    r = client.post("/api/events", headers=auth(B01), json={
        "title": "Grosse campagne test", "category": "campagne_de_souscription",
        "start": "2026-11-12T09:00:00+01:00", "end": "2026-11-13T20:00:00+01:00",
        "channels": ["ECOMMERCE"], "impact": "eleve", "visibility": "publie_immediatement"}).json()
    assert r["status"] == "en_attente" and r["visibility"] == "soumis_validation"
    assert client.get(f"/api/events/{r['event_id']}", headers=auth(B02)).status_code == 404
    with SessionLocal() as db:
        assert r["event_id"] not in {e.event_id for e in _counting_events(db, "BNK_01")}  # pending never counts


def test_check8_only_the_right_person_validates():  # [check 8]
    eid = client.post("/api/events", headers=auth(B01), json={
        "title": "Validation test", "category": "tranche_aadl", "start": "2026-11-14T09:00:00+01:00",
        "end": "2026-11-14T20:00:00+01:00", "channels": ["ECOMMERCE"], "impact": "eleve",
        "visibility": "soumis_validation"}).json()["event_id"]
    assert client.post(f"/api/events/{eid}/approve", json={}, headers=auth(B01)).status_code == 403
    assert client.post(f"/api/events/{eid}/approve", json={}, headers=auth(B01_ADM)).status_code == 403
    assert client.post(f"/api/events/{eid}/approve", json={}, headers=auth(B02_ADM)).status_code in (403, 404)
    assert client.post(f"/api/events/{eid}/approve", json={}, headers=auth(CENTRAL)).status_code == 200
    with SessionLocal() as db:
        assert eid in {e.event_id for e in _counting_events(db, "BNK_01")}  # approved -> counts for BNK_01 only
        assert eid not in {e.event_id for e in _counting_events(db, "BNK_02")}


def test_check9_rejection_needs_comment_and_never_counts():  # [check 9]
    eid = client.post("/api/events", headers=auth(B01), json={
        "title": "Rejet test", "category": "promotion_commercant", "start": "2026-11-16T09:00:00+01:00",
        "end": "2026-11-16T20:00:00+01:00", "channels": ["TPE"], "impact": "moyen",
        "visibility": "soumis_validation"}).json()["event_id"]
    assert client.post(f"/api/events/{eid}/reject", json={}, headers=auth(CENTRAL)).status_code == 422
    assert client.post(f"/api/events/{eid}/reject", json={"comment": "Hors périmètre"},
                       headers=auth(CENTRAL)).json()["status"] == "rejete"
    with SessionLocal() as db:
        counting = {e.event_id for e in _counting_events(db, "BNK_01")}
        assert eid not in counting and "DEC_0008" not in counting  # DEC_0008 = seeded rejected BNK_01 event


def test_check11_admin_routes_refuse_bank_admin():  # [check 11]
    assert client.get("/api/admin/users", headers=auth(B01_ADM)).status_code == 403
    assert client.put("/api/admin/alert-rules", json=[], headers=auth(B01_ADM)).status_code == 403
    assert client.put("/api/admin/validation-rules", json=[], headers=auth(B01_ADM)).status_code == 403
