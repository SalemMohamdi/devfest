"""BE-3 — login / me / demo-accounts. Needs a seeded DB (`python -m backend.scripts.seed`), skipped otherwise."""
from datetime import timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect

from backend.app.config import settings
from backend.app.db import engine
from backend.app.main import app
from backend.app.security import JWT_ALGORITHM
from backend.app.timeutil import now

if "users" not in inspect(engine).get_table_names():
    pytest.skip("database not seeded", allow_module_level=True)

client = TestClient(app)


def login(user_id: str, password: str = settings.demo_password):
    return client.post("/api/auth/login", json={"user_id": user_id, "password": password})


def test_login_ok_returns_token_and_user():
    r = login("USR_B01_U01")
    assert r.status_code == 200
    body = r.json()
    assert body["access_token"]
    assert body["user"] == {
        "user_id": "USR_B01_U01", "role": "bank_user", "bank_id": "BNK_01",
        "full_name": body["user"]["full_name"],
    }
    assert "password_hash" not in body["user"] and "email" not in body["user"]


def test_central_admin_has_no_bank():
    r = login("USR_ADM_00")
    assert r.status_code == 200
    assert r.json()["user"]["role"] == "central_admin"
    assert r.json()["user"]["bank_id"] is None


@pytest.mark.parametrize("user_id,password", [("USR_B01_U01", "wrong"), ("USR_NOPE", "whatever")])
def test_bad_credentials_401(user_id, password):
    r = login(user_id, password)
    assert r.status_code == 401
    assert r.json() == {"detail": "Invalid user_id or password"}  # same message: don't reveal which part was wrong


def test_me_with_token():
    token = login("USR_B02_U01").json()["access_token"]
    r = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.json()["user_id"] == "USR_B02_U01"
    assert r.json()["bank_id"] == "BNK_02"


@pytest.mark.parametrize("headers", [
    {},
    {"Authorization": "Bearer not-a-jwt"},
    {"Authorization": "Basic abc"},
])
def test_me_without_valid_token_401(headers):
    assert client.get("/api/auth/me", headers=headers).status_code == 401


def test_me_expired_or_forged_token_401():
    expired = jwt.encode({"sub": "USR_B01_U01", "exp": now() - timedelta(minutes=1)},
                         settings.jwt_secret, algorithm=JWT_ALGORITHM)
    forged = jwt.encode({"sub": "USR_ADM_00", "exp": now() + timedelta(hours=1)},
                        "someone-elses-secret-that-is-long-enough", algorithm=JWT_ALGORITHM)
    for token in (expired, forged):
        assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_demo_accounts_lists_users_without_secrets():
    r = client.get("/api/auth/demo-accounts")
    assert r.status_code == 200
    accounts = r.json()
    ids = [a["user_id"] for a in accounts]
    assert {"USR_ADM_00", "USR_B01_U01", "USR_B02_U01"} <= set(ids)
    assert all(set(a) == {"user_id", "role", "bank_id", "full_name"} for a in accounts)


def test_demo_accounts_hidden_outside_demo_mode(monkeypatch):
    monkeypatch.setattr(settings, "demo_mode", False)
    assert client.get("/api/auth/demo-accounts").status_code == 404
