"""Bank isolation (CLAUDE.md §7.5). BE-4 part: /banks, /history and scope.can_see_event.
Event/forecast/alert/audit isolation checks are added with BE-5..BE-9 (BE-10 with M4).
Needs a seeded DB (`python -m backend.scripts.seed`), skipped otherwise.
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
    assert len(m["categories"]) == 16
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
