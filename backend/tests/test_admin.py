"""BE-9 — /admin/users, /admin/categories, /admin/validation-rules, /model/metrics. Test DB copy (conftest.py).
Done when: the central admin can change the +30 % threshold and the next run uses it.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select

from backend.app.config import settings
from backend.app.db import SessionLocal, engine
from backend.app.main import app
from backend.app.models import AuditLog
from backend.app.routers import model as model_router

if "users" not in inspect(engine).get_table_names():
    pytest.skip("database not seeded", allow_module_level=True)

client = TestClient(app)
_tokens: dict[str, str] = {}
CENTRAL, B01, B01_ADM = "USR_ADM_00", "USR_B01_U01", "USR_B01_ADM"


def auth(user_id: str, password: str | None = None) -> dict:
    if password or user_id not in _tokens:
        r = client.post("/api/auth/login", json={"user_id": user_id, "password": password or settings.demo_password})
        assert r.status_code == 200, r.text
        _tokens[user_id] = r.json()["access_token"]
    return {"Authorization": f"Bearer {_tokens[user_id]}"}


def audit_rows(entity_id: str) -> list[AuditLog]:
    with SessionLocal() as db:
        return list(db.scalars(select(AuditLog).where(AuditLog.entity_id == entity_id).order_by(AuditLog.audit_id)))


@pytest.mark.parametrize("method,path", [
    ("get", "/api/admin/users"), ("post", "/api/admin/users"), ("patch", "/api/admin/users/USR_B01_U01"),
    ("get", "/api/admin/categories"), ("post", "/api/admin/categories"),
    ("get", "/api/admin/validation-rules"), ("put", "/api/admin/validation-rules"),
])
def test_admin_routes_central_only(method, path):
    for who in (B01, B01_ADM):
        r = getattr(client, method)(path, headers=auth(who), **({} if method == "get" else {"json": {}}))
        assert r.status_code in (403, 422) and (r.status_code == 403 or method != "get")
        if method == "get":
            assert r.status_code == 403


# ---------- the "done when": threshold change used by the next run ----------
def test_threshold_change_is_used_by_next_run():
    h = auth(CENTRAL)
    original = client.get("/api/admin/alert-rules", headers=h).json()
    before = client.post("/api/forecasts/run", json={"bank_id": "BNK_03"}, headers=h).json()["alerts_created"]
    lowered = [{**r, "pct_increase": 5} if r["bank_id"] is None and r["channel"] is None else r for r in original]
    assert client.put("/api/admin/alert-rules", json=lowered, headers=h).status_code == 200
    try:
        after = client.post("/api/forecasts/run", json={"bank_id": "BNK_03"}, headers=h).json()["alerts_created"]
        assert after > before
    finally:
        client.put("/api/admin/alert-rules", json=original, headers=h)


# ---------- users ----------
def test_create_user_then_login_then_deactivate():
    h = auth(CENTRAL)
    body = {"user_id": "USR_B01_U09", "role": "bank_user", "bank_id": "BNK_01",
            "full_name": "Opérateur test", "email": "op.test@banque-sim.dz"}
    r = client.post("/api/admin/users", json=body, headers=h)
    assert r.status_code == 201 and r.json()["active"] is True and "password_hash" not in r.json()
    assert client.post("/api/admin/users", json=body, headers=h).status_code == 409
    assert [a.action for a in audit_rows("USR_B01_U09")] == ["USER_CREATE"]

    token = auth("USR_B01_U09")  # default password = DEMO_PASSWORD
    assert client.get("/api/auth/me", headers=token).json()["bank_id"] == "BNK_01"

    r = client.patch("/api/admin/users/USR_B01_U09", json={"active": False, "full_name": "Opérateur parti"}, headers=h)
    assert r.status_code == 200 and r.json()["active"] is False
    assert client.get("/api/auth/me", headers=token).status_code == 401  # deactivated -> token refused at once
    assert client.post("/api/auth/login", json={"user_id": "USR_B01_U09", "password": settings.demo_password}
                       ).status_code == 401
    assert sorted(a.field_changed for a in audit_rows("USR_B01_U09")[1:]) == ["active", "full_name"]


def test_password_change_is_audited_without_the_value():
    h = auth(CENTRAL)
    client.post("/api/admin/users", headers=h, json={"user_id": "USR_B02_U09", "role": "bank_user",
                                                      "bank_id": "BNK_02", "full_name": "Test pw", "email": "t@x.dz"})
    new_pw = "un-autre-mot-de-passe-test"
    assert client.patch("/api/admin/users/USR_B02_U09", json={"password": new_pw}, headers=h).status_code == 200
    auth("USR_B02_U09", password=new_pw)
    row = audit_rows("USR_B02_U09")[-1]
    assert row.field_changed == "password" and row.old_value is None and row.new_value is None
    assert new_pw not in (row.comment or "")


@pytest.mark.parametrize("body", [
    {"role": "bank_user", "bank_id": None},
    {"role": "bank_user", "bank_id": "BNK_99"},
    {"role": "central_admin", "bank_id": "BNK_01"},
    {"role": "superadmin", "bank_id": "BNK_01"},
])
def test_user_role_bank_consistency(body):
    full = {"user_id": "USR_BAD_01", "full_name": "Mauvais", "email": "x@x.dz", **body}
    assert client.post("/api/admin/users", json=full, headers=auth(CENTRAL)).status_code == 422


def test_central_admin_cannot_lock_themself_out():
    h = auth(CENTRAL)
    assert client.patch("/api/admin/users/USR_ADM_00", json={"active": False}, headers=h).status_code == 400
    assert client.patch("/api/admin/users/USR_ADM_00", json={"role": "bank_user", "bank_id": "BNK_01"},
                        headers=h).status_code == 400


# ---------- categories ----------
def test_create_category():
    h = auth(CENTRAL)
    r = client.post("/api/admin/categories", headers=h,
                    json={"label_fr": "Campagne fiscale", "effect_group": "admin_deadline", "source": "declared"})
    assert r.status_code == 201 and r.json()["code"] == "campagne_fiscale"
    assert client.post("/api/admin/categories", headers=h, json={
        "label_fr": "Campagne fiscale", "effect_group": "admin_deadline", "source": "declared"}).status_code == 409
    assert client.post("/api/admin/categories", headers=h, json={
        "label_fr": "X groupe", "effect_group": "inconnu", "source": "declared"}).status_code == 422
    # usable at once by a bank declaring an event
    e = client.post("/api/events", headers=auth(B01), json={
        "title": "Campagne fiscale test", "category": "campagne_fiscale", "start": "2026-11-20T09:00:00+01:00",
        "end": "2026-11-20T18:00:00+01:00", "channels": ["ECOMMERCE"], "impact": "faible",
        "visibility": "soumis_validation"})
    assert e.status_code == 201


# ---------- validation rules ----------
def test_validation_rules_update_is_used_and_audited():
    h = auth(CENTRAL)
    rules = client.get("/api/admin/validation-rules", headers=h).json()
    assert len(rules) == 6
    user_publish = next(r for r in rules if (r["role"], r["visibility"]) == ("bank_user", "publie_immediatement"))
    assert user_publish["max_impact_auto"] == "faible"

    changed = {**user_publish, "max_impact_auto": "moyen"}
    assert client.put("/api/admin/validation-rules", json=[changed], headers=h).status_code == 200
    try:
        e = client.post("/api/events", headers=auth(B01), json={
            "title": "Promo moyenne", "category": "promotion_commercant", "start": "2026-11-21T09:00:00+01:00",
            "end": "2026-11-21T18:00:00+01:00", "channels": ["TPE"], "impact": "moyen",
            "visibility": "publie_immediatement"}).json()
        assert e["status"] == "approuve"  # was forced to validation before the change
        row = audit_rows(f"validation_rule_{user_publish['id']}")[-1]
        assert (row.action, row.old_value, row.new_value) == ("RULE_UPDATE", "faible", "moyen")
    finally:
        client.put("/api/admin/validation-rules", json=[user_publish], headers=h)


@pytest.mark.parametrize("patch", [
    {"max_impact_auto": "enorme"},
    {"role": "bank_admin"},              # role/visibility are fixed
    {"validator_role": "bank_user"},
])
def test_validation_rules_bad_input(patch):
    h = auth(CENTRAL)
    rule = client.get("/api/admin/validation-rules", headers=h).json()[3]
    assert client.put("/api/admin/validation-rules", json=[{**rule, **patch}], headers=h).status_code == 422


def test_soumis_validation_always_needs_a_human():
    h = auth(CENTRAL)
    rule = next(r for r in client.get("/api/admin/validation-rules", headers=h).json()
                if r["visibility"] == "soumis_validation")
    r = client.put("/api/admin/validation-rules", json=[{**rule, "max_impact_auto": "eleve"}], headers=h)
    assert r.status_code == 422


# ---------- model metrics ----------
def test_model_metrics_reads_saved_catboost_benchmark(tmp_path, monkeypatch):
    benchmark = model_router.METRICS_FILE.read_bytes()
    path = tmp_path / "forecast_metrics.csv"
    monkeypatch.setattr(model_router, "METRICS_FILE", path)
    r = client.get("/api/model/metrics", headers=auth(B01))
    assert r.status_code == 404
    path.write_bytes(benchmark)
    r = client.get("/api/model/metrics", headers=auth(B01))
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["model_version"] == "stage6_catboost"
    assert [row["horizon"] for row in data["horizons"]] == ["1h", "24h", "168h"]
    assert all(row["selected"] == "catboost" for row in data["horizons"])
    slices = data["by_channel"]
    assert len(slices) == 15
    assert {(row["horizon"], row["channel"]) for row in slices} == {
        (horizon, channel)
        for horizon in ("1h", "24h", "168h")
        for channel in ("TPE", "GAB", "ECOMMERCE", "MOBILE", "GUICHET")
    }
    gab = next(row for row in slices if row["channel"] == "GAB" and row["horizon"] == "24h")
    assert gab["baseline_wape"] == pytest.approx(0.31642)
    assert gab["model_wape"] == pytest.approx(0.193297, abs=1e-6)
    assert data["feature_importance"]
    assert client.get("/api/model/metrics").status_code == 401
