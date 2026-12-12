"""Smart Window Advisor (GET /api/forecasts/windows): decision support for movable bank events.
Checks: scope (own bank only, 403 / 400 / 401), the 3 suggestions are inside the 7-day forecast, do not overlap,
are ranked by the stated criterion and never worse than the slot the user chose; nothing is written.
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, inspect, select

from backend.app.config import settings
from backend.app.db import SessionLocal, engine
from backend.app.main import app
from backend.app.models import AuditLog, Event
from backend.app.timeutil import parse_iso

if "events" not in inspect(engine).get_table_names():
    pytest.skip("database not seeded", allow_module_level=True)

client = TestClient(app)
CENTRAL, B01, B02 = "USR_ADM_00", "USR_B01_U01", "USR_B02_U01"
_tokens: dict[str, str] = {}
MAINTENANCE = {"category": "maintenance_ou_incident_planifie", "channels": "GAB,TPE", "duration_hours": 4}
CAMPAIGN = {"category": "campagne_de_factures", "channels": "ECOMMERCE,MOBILE", "duration_hours": 48}


def auth(user_id: str) -> dict:
    if user_id not in _tokens:
        r = client.post("/api/auth/login", json={"user_id": user_id, "password": settings.demo_password})
        _tokens[user_id] = r.json()["access_token"]
    return {"Authorization": f"Bearer {_tokens[user_id]}"}


def advice(user_id: str = B01, **params) -> dict:
    r = client.get("/api/forecasts/windows", params=params, headers=auth(user_id))
    assert r.status_code == 200, r.text
    return r.json()


def hours_between(a: str, b: str) -> int:
    return round((parse_iso(b) - parse_iso(a)).total_seconds() / 3600)


@pytest.mark.parametrize("params,metric", [(MAINTENANCE, "volume"), (CAMPAIGN, "projected_peak")])
def test_three_ranked_non_overlapping_slots_inside_the_horizon(params, metric):
    a = advice(**params, start="2026-11-05T12:00:00+01:00")
    assert a["bank_id"] == "BNK_01" and a["mode"] == ("reduction" if metric == "volume" else "addition")
    assert len(a["windows"]) == 3 and [w["rank"] for w in a["windows"]] == [1, 2, 3]
    n = params["duration_hours"]
    for w in a["windows"]:
        assert w["start"].endswith("+01:00") and hours_between(w["start"], w["end"]) == n - 1
        assert a["horizon_start"] <= w["start"] and w["end"] <= a["horizon_end"]
    # option 1 is the best slot of the whole week, so never worse than the one the user chose
    # (options 2 and 3 must not overlap option 1, so they can be: the panel then shows a "+" in orange)
    assert a["windows"][0][metric] <= a["requested"][metric]
    values = [w[metric] for w in a["windows"]]
    assert values == sorted(values)                          # best first
    starts = sorted(w["start"] for w in a["windows"])
    assert all(hours_between(x, y) >= n for x, y in zip(starts, starts[1:]))  # no overlap
    if metric == "projected_peak":
        assert all(w["capacity_pct"] is not None for w in a["windows"])   # shown as a ratio to capacity
    assert "pas une certitude" in a["note"]


def test_requested_slot_outside_the_horizon_is_not_compared():
    a = advice(**MAINTENANCE, start="2026-12-01T10:00:00+01:00")
    assert a["requested"] is None and len(a["windows"]) == 3
    assert all(w.get("change_pct") is None for w in a["windows"])


def test_scope_and_validation():
    url = "/api/forecasts/windows"
    assert client.get(url, params=MAINTENANCE).status_code == 401
    assert client.get(url, params={**MAINTENANCE, "bank_id": "BNK_01"}, headers=auth(B02)).status_code == 403
    assert client.get(url, params=MAINTENANCE, headers=auth(CENTRAL)).status_code == 400   # must choose a bank
    assert advice(CENTRAL, **MAINTENANCE, bank_id="BNK_03")["bank_id"] == "BNK_03"
    assert advice(B02, **MAINTENANCE)["bank_id"] == "BNK_02"                                  # own bank by default
    assert client.get(url, params={**MAINTENANCE, "category": "ramadan"}, headers=auth(B01)).status_code == 422
    assert client.get(url, params={**MAINTENANCE, "channels": "FAX"}, headers=auth(B01)).status_code == 422
    assert client.get(url, params={**MAINTENANCE, "duration_hours": 0}, headers=auth(B01)).status_code == 422


def test_read_only_suggestion_writes_nothing():
    with SessionLocal() as db:
        before = (db.scalar(select(func.count()).select_from(Event)), db.scalar(select(func.count()).select_from(AuditLog)))
    advice(**MAINTENANCE)
    advice(**CAMPAIGN)
    with SessionLocal() as db:
        after = (db.scalar(select(func.count()).select_from(Event)), db.scalar(select(func.count()).select_from(AuditLog)))
    assert after == before


def test_advisor_texts_respect_the_wording_rule():
    from pathlib import Path

    text = (Path(__file__).resolve().parents[2] / "frontend" / "src" / "components" / "WindowAdvisor.jsx").read_text(
        encoding="utf-8").lower() + str(advice(**CAMPAIGN)).lower()
    for word in ("surcharge", "saturation", "overload", "crash"):
        assert word not in text
