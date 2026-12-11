"""Audit log (CLAUDE.md §7.7): append-only, read through GET /audit with role scoping."""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect

from backend.app.config import settings
from backend.app.db import engine
from backend.app.main import app

ROOT = Path(__file__).resolve().parents[2]
client = TestClient(app)
_tokens: dict[str, str] = {}
CENTRAL, B01, B01_ADM, B02_ADM = "USR_ADM_00", "USR_B01_U01", "USR_B01_ADM", "USR_B02_ADM"
seeded = pytest.mark.skipif("audit_log" not in inspect(engine).get_table_names(), reason="database not seeded")


def auth(user_id: str) -> dict:
    if user_id not in _tokens:
        r = client.post("/api/auth/login", json={"user_id": user_id, "password": settings.demo_password})
        _tokens[user_id] = r.json()["access_token"]
    return {"Authorization": f"Bearer {_tokens[user_id]}"}


# ---------- append-only, by construction ----------
def test_no_route_can_change_audit_rows():
    paths = app.openapi()["paths"]  # app.routes hides routes of included routers in this FastAPI version
    audit_paths = {p: ops for p, ops in paths.items() if "audit" in p}
    assert "/api/audit" in audit_paths
    for path, ops in audit_paths.items():
        assert set(ops) <= {"get"}, (path, set(ops))


def test_no_code_updates_or_deletes_audit_rows():
    pattern = re.compile(r"(update|delete)\(\s*AuditLog|AuditLog\b.*\.(delete|update)\(|DELETE\s+FROM\s+audit_log|"
                         r"UPDATE\s+audit_log", re.I)
    for path in (ROOT / "backend" / "app").rglob("*.py"):
        for line in path.read_text(encoding="utf-8").splitlines():
            assert not pattern.search(line), f"{path.name}: {line.strip()}"


# ---------- reading ----------
@seeded
def test_central_admin_reads_everything_newest_first():
    rows = client.get("/api/audit", params={"limit": 5000}, headers=auth(CENTRAL)).json()
    assert len(rows) >= 249
    stamps = [r["action_timestamp"] for r in rows]
    assert stamps == sorted(stamps, reverse=True)


@seeded
def test_bank_user_forbidden():
    assert client.get("/api/audit", headers=auth(B01)).status_code == 403


@seeded
def test_bank_admin_sees_only_own_bank():
    rows = client.get("/api/audit", params={"limit": 5000}, headers=auth(B01_ADM)).json()
    ids = {r["entity_id"] for r in rows}
    assert "DEC_0004" in ids  # BNK_01 declared event
    assert "DEC_0026" not in ids and "DEC_0018" not in ids  # BNK_02 events
    assert not any(i.startswith("CAL_") for i in ids)  # shared calendar = central admin's entities
    assert "DEC_0026" in {r["entity_id"] for r in client.get(
        "/api/audit", params={"limit": 5000}, headers=auth(B02_ADM)).json()}


@seeded
def test_filters():
    h = auth(CENTRAL)
    rows = client.get("/api/audit", params={"entity_id": "DEC_0014"}, headers=h).json()
    assert {r["entity_id"] for r in rows} == {"DEC_0014"} and len(rows) >= 2
    rejects = client.get("/api/audit", params={"action": "REJECT"}, headers=h).json()
    assert rejects and all(r["action"] == "REJECT" for r in rejects)
    by_actor = client.get("/api/audit", params={"actor": "USR_B05_U02"}, headers=h).json()
    assert by_actor and all(r["actor_user_id"] == "USR_B05_U02" for r in by_actor)
    nov = client.get("/api/audit", params={"start": "2026-11-01T00:00:00+01:00",
                                           "end": "2026-11-30T23:59:59+01:00"}, headers=h).json()
    assert nov and all("2026-11-01" <= r["action_timestamp"] <= "2026-11-30T23:59:59+01:00" for r in nov)
    assert client.get("/api/audit", params={"start": "hier"}, headers=h).status_code == 422
