"""Pics inexpliqués (GET /api/deviations, POST /api/deviations/{id}/dismiss).
Checks: the rule (pure function), bank isolation, the human loop (declare the cause -> "explique"; dismiss needs a
comment, is audited and final), and that rejected events never explain anything.
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect

from backend.app.config import settings
from backend.app.db import engine
from backend.app.main import app
from backend.app.models import Event
from backend.app.services import deviations as dv
from backend.app.services.alerts import MAX_GAP_HOURS
from backend.app.timeutil import parse_iso, to_iso
from datetime import timedelta

if "events" not in inspect(engine).get_table_names():
    pytest.skip("database not seeded", allow_module_level=True)

client = TestClient(app)
CENTRAL, B01, B02, B01_ADM = "USR_ADM_00", "USR_B01_U01", "USR_B02_U01", "USR_B01_ADM"
_tokens: dict[str, str] = {}


def auth(user_id: str) -> dict:
    if user_id not in _tokens:
        r = client.post("/api/auth/login", json={"user_id": user_id, "password": settings.demo_password})
        _tokens[user_id] = r.json()["access_token"]
    return {"Authorization": f"Bearer {_tokens[user_id]}"}


def deviations(user_id: str, **params) -> dict:
    r = client.get("/api/deviations", params=params, headers=auth(user_id))
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- the rule (no database)
def _p(lead, y, lo, hi, obs, ch="GAB"):
    return {"channel": ch, "ts": f"2026-10-25T{lead:02d}:00:00+01:00", "lead": lead, "yhat": y, "lo": lo, "hi": hi,
            "observed": obs}


def test_rule_needs_a_big_gap_outside_the_range():
    assert dv.direction_of(_p(1, 1000, 800, 1200, 1900), 100) == "hausse"
    assert dv.direction_of(_p(1, 1000, 800, 1200, 1700), 100) is None      # outside the range but only x1.7
    assert dv.direction_of(_p(1, 1000, 800, 2000, 1900), 100) is None      # x1.9 but inside a wide range
    assert dv.direction_of(_p(1, 1000, 800, 1200, 400), 100) == "baisse"
    assert dv.direction_of(_p(1, 80, 60, 100, 10), 100) is None            # night-time: below min_volume
    assert dv.direction_of(_p(1, 1000, 800, 1200, None), 100) is None      # feed gap is never a deviation


def test_hours_are_grouped_and_events_on_the_channel_explain_them():
    pts = [_p(1, 1000, 800, 1200, 2000), _p(2, 1000, 800, 1200, 1000), _p(3, 1000, 800, 1200, 2100),
           _p(3 + MAX_GAP_HOURS + 2, 1000, 800, 1200, 2200), _p(5, 1000, 800, 1200, 2500, ch="TPE")]
    ev = Event(event_id="CAL_9999", source="calendar", status="confirme", title="x", visibility="public",
               start="2026-10-25T04:00:00+01:00", end="2026-10-25T06:00:00+01:00", channels="TPE")
    found = {(d["channel"], d["start"][11:13]): d for d in dv.find(pts, "BNK_01", [ev], 100)}
    assert set(found) == {("GAB", "01"), ("GAB", f"{3 + MAX_GAP_HOURS + 2:02d}"), ("TPE", "05")}
    assert found[("GAB", "01")]["hours"] == 2                               # 1 h dip does not split
    assert found[("TPE", "05")]["linked_event_ids"] == ["CAL_9999"]
    assert found[("GAB", "01")]["linked_event_ids"] == []                   # event on another channel
    rejected = Event(event_id="DEC_9999", source="declared", bank_id="BNK_01", status="rejete", title="x",
                     visibility="soumis_validation", start=ev.start, end=ev.end, channels="TPE")
    assert dv.find(pts, "BNK_01", [rejected], 100)[-1]["linked_event_ids"] == []


# ---------------------------------------------------------------- API
def test_scope_window_and_shape():
    a = deviations(CENTRAL)
    assert a["window_start"] == "2026-10-24T23:00:00+01:00" and a["window_end"] == settings.as_of
    assert set(a["counts"]) == {"BNK_01", "BNK_02", "BNK_03", "BNK_04", "BNK_05"}
    assert a["items"], "the replay week has deviations"
    for d in a["items"]:
        assert a["window_start"] < d["start"] <= d["end"] <= a["window_end"]
        assert d["status"] in ("a_traiter", "explique", "ignore")
        assert (d["observed"] > d["hi"]) if d["direction"] == "hausse" else (d["observed"] < d["lo"])
    mine = deviations(B01)
    assert list(mine["counts"]) == ["BNK_01"] and {d["bank_id"] for d in mine["items"]} <= {"BNK_01"}
    assert client.get("/api/deviations", params={"bank_id": "BNK_01"}, headers=auth(B02)).status_code == 403
    assert client.get("/api/deviations").status_code == 401


def test_declaring_the_cause_explains_it_and_only_for_that_bank():
    todo = next((d for d in deviations(B01)["items"] if d["status"] == "a_traiter"), None)
    if todo is None:
        pytest.skip("no BNK_01 deviation left to explain")
    body = {"title": "Cause de l'écart (test)", "category": "promotion_commercant", "start": todo["start"],
            "end": to_iso(parse_iso(todo["end"]) + timedelta(hours=1)),  # like the page: last hour included
            "channels": [todo["channel"]], "impact": "moyen", "visibility": "soumis_validation"}
    r = client.post("/api/events", json=body, headers=auth(B01))
    assert r.status_code == 201, r.text
    event_id = r.json()["event_id"]
    after = {d["deviation_id"]: d for d in deviations(B01)["items"]}[todo["deviation_id"]]
    assert after["status"] == "explique" and event_id in after["linked_event_ids"]
    # a pending event of BNK_01 is not visible to BNK_02: it can never explain BNK_02's deviations
    assert all(event_id not in d["linked_event_ids"] for d in deviations(B02)["items"])
    # once explained it can't be dismissed
    r = client.post(f"/api/deviations/{todo['deviation_id']}/dismiss", json={"comment": "test"}, headers=auth(B01))
    assert r.status_code == 409


def test_dismiss_needs_a_comment_is_scoped_audited_and_final():
    todo = next((d for d in deviations(B01)["items"] if d["status"] == "a_traiter"), None)
    if todo is None:
        pytest.skip("no BNK_01 deviation left to dismiss")
    url = f"/api/deviations/{todo['deviation_id']}/dismiss"
    assert client.post(url, json={"comment": "  "}, headers=auth(B01)).status_code == 422
    assert client.post(url, json={"comment": "pas ma banque"}, headers=auth(B02)).status_code == 403
    r = client.post(url, json={"comment": "Opération ponctuelle connue"}, headers=auth(B01))
    assert r.status_code == 200 and r.json()["status"] == "ignore"
    assert r.json()["review"]["actor_user_id"] == B01
    assert client.post(url, json={"comment": "encore"}, headers=auth(B01)).status_code == 409
    rows = client.get("/api/audit", params={"entity_id": todo["deviation_id"]}, headers=auth(B01_ADM)).json()
    assert [(x["action"], x["new_value"]) for x in rows] == [("DISMISS", "ignore")]
    assert client.get("/api/audit", params={"entity_id": todo["deviation_id"]},
                      headers=auth("USR_B02_ADM")).json() == []           # other bank's admin doesn't see it
    assert client.post("/api/deviations/DEV_BNK_01_GAB_2020010100_H/dismiss", json={"comment": "xxx"},
                       headers=auth(B01)).status_code == 404


def test_texts_respect_the_wording_rule():
    from pathlib import Path

    text = (Path(__file__).resolve().parents[2] / "frontend" / "src" / "pages" / "Deviations.jsx").read_text(
        encoding="utf-8").lower() + str(deviations(CENTRAL)).lower()
    for word in ("surcharge", "saturation", "overload", "crash"):
        assert word not in text
