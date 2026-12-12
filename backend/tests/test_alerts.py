"""BE-8 — alert engine, /alerts, ack, /admin/alert-rules. Runs on the test DB copy (conftest.py).
Done when: a run with a +40 % hour creates one "Pic de volume attendu" alert with priority, horizon,
reason and action; the ack is audited.
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select

from backend.app.config import settings
from backend.app.db import SessionLocal, engine
from backend.app.main import app
from backend.app.models import AlertRule, AuditLog, Bank, Event
from backend.app.services.alerts import build_alerts

client = TestClient(app)
_tokens: dict[str, str] = {}
CENTRAL, B01, B01_ADM, B02 = "USR_ADM_00", "USR_B01_U01", "USR_B01_ADM", "USR_B02_U01"
DEFAULT = AlertRule(bank_id=None, channel=None, pct_increase=30.0, min_volume=100.0, abs_threshold=None,
                    capacity_pct=85.0)
seeded = pytest.mark.skipif("alerts" not in inspect(engine).get_table_names(), reason="database not seeded")


def auth(user_id: str) -> dict:
    if user_id not in _tokens:
        r = client.post("/api/auth/login", json={"user_id": user_id, "password": settings.demo_password})
        _tokens[user_id] = r.json()["access_token"]
    return {"Authorization": f"Bearer {_tokens[user_id]}"}


def week(spikes: dict[int, float], channel="TPE", flat=1000.0, big=10000.0) -> list[dict]:
    """168 h of a small channel (with spikes: {lead: yhat}) + a big flat GAB channel."""
    pts = []
    for lead in range(1, 169):
        ts = f"2026-11-{1 + (lead - 1) // 24:02d}T{(lead - 1) % 24:02d}:00:00+01:00"
        pts.append({"channel": channel, "lead": lead, "ts": ts, "yhat": spikes.get(lead, flat), "normal": flat})
        pts.append({"channel": "GAB", "lead": lead, "ts": ts, "yhat": big, "normal": big})
    return pts


BANK = Bank(bank_id="BNK_01", capacity_tx_per_hour=50000)


# ---------- engine (pure) ----------
def test_one_plus_40_hour_makes_one_alert():
    made = build_alerts(week({30: 1400.0}), BANK, [DEFAULT], [])
    assert len(made) == 1  # TPE only: the bank total moves +3.6 %, below the threshold
    a = made[0]
    assert a["title"] == "Pic de volume attendu" and a["channel"] == "TPE"
    assert a["start"] == a["end"] == "2026-11-02T05:00:00+01:00"
    assert a["horizon"] == "168h" and a["priority"] == "moyenne" and a["pct_vs_normal"] == 40.0
    assert a["reason"] == "Prévision 1 400 tx/h, +40 % vs niveau habituel"
    assert a["suggested_action"] == "Prévenir le support commerçants"
    assert a["status"] == "nouvelle" and a["capacity_pct"] is None


def test_priority_and_horizon():
    assert build_alerts(week({1: 1400.0}), BANK, [DEFAULT], [])[0]["horizon"] == "1h"
    near = build_alerts(week({10: 1400.0}), BANK, [DEFAULT], [])[0]
    assert (near["horizon"], near["priority"]) == ("24h", "haute")  # lead <= 24 and >= +40 %
    assert build_alerts(week({100: 1700.0}), BANK, [DEFAULT], [])[0]["priority"] == "haute"  # >= +60 %
    assert build_alerts(week({100: 1300.0}), BANK, [DEFAULT], [])[0]["priority"] == "moyenne"
    assert build_alerts(week({100: 1290.0}), BANK, [DEFAULT], []) == []  # below +30 %


def test_consecutive_hours_grouped_and_events_linked():
    ev = Event(event_id="DEC_0099", title="Billetterie", status="approuve", channels="TPE",
               start="2026-11-02T04:00:00+01:00", end="2026-11-02T08:00:00+01:00")
    other = Event(event_id="DEC_0098", title="Autre canal", status="approuve", channels="MOBILE",
                  start="2026-11-02T04:00:00+01:00", end="2026-11-02T08:00:00+01:00")
    made = build_alerts(week({30: 1400.0, 31: 1600.0, 32: 1350.0, 40: 1500.0}), BANK, [DEFAULT], [ev, other])
    assert [(a["start"], a["end"]) for a in made] == [
        ("2026-11-02T05:00:00+01:00", "2026-11-02T07:00:00+01:00"),
        ("2026-11-02T15:00:00+01:00", "2026-11-02T15:00:00+01:00"),
    ]
    assert made[0]["pct_vs_normal"] == 60.0 and made[0]["reason"].startswith("Prévision max 1 600 tx/h")
    assert made[0]["linked_event_ids"] == "DEC_0099" and "DEC_0099 Billetterie (approuvé)" in made[0]["reason"]
    assert made[1]["linked_event_ids"] == ""


def test_short_dips_do_not_split_an_alert():
    """BUG-02: peak hours separated by a dip of 1-2 hours make ONE alert; a gap of 3+ hours makes two."""
    one = build_alerts(week({30: 1400.0, 31: 1400.0, 33: 1500.0, 36: 1400.0}), BANK, [DEFAULT], [])
    assert [(a["start"], a["end"]) for a in one] == [("2026-11-02T05:00:00+01:00", "2026-11-02T11:00:00+01:00")]
    assert one[0]["pct_vs_normal"] == 50.0 and one[0]["reason"].startswith("Prévision max 1 500 tx/h")
    two = build_alerts(week({30: 1400.0, 34: 1400.0}), BANK, [DEFAULT], [])  # 3 hours below the threshold
    assert len(two) == 2


def test_min_volume_and_abs_threshold():
    assert build_alerts(week({50: 80.0}, flat=50.0), BANK, [DEFAULT], []) == []  # +60 % but < 100 tx/h
    rule = AlertRule(bank_id="BNK_01", channel="TPE", pct_increase=30.0, min_volume=100.0, abs_threshold=1100.0,
                     capacity_pct=85.0)
    made = build_alerts(week({50: 1150.0}), BANK, [DEFAULT, rule], [])  # +15 % but above 1 100 tx/h
    assert len(made) == 1 and made[0]["priority"] == "basse"


def test_capacity_ratio_on_bank_total():
    made = build_alerts(week({}, big=10000.0), Bank(bank_id="BNK_01", capacity_tx_per_hour=11500), [DEFAULT], [])
    total = [a for a in made if a["channel"] is None]
    assert len(total) == 1  # 11 000 / 11 500 = 95.7 % for all 168 hours -> one long alert
    a = total[0]
    assert a["capacity_pct"] == 95.7 and a["priority"] == "haute"
    assert "Prévision = 95.7 % de la capacité nominale (11 500 tx/h)" in a["reason"]
    assert a["suggested_action"] == "Vérifier la marge de capacité avec l'équipe infrastructure"


# ---------- API ----------
@seeded
def test_alert_rules_admin_and_runs_create_alerts():
    h = auth(CENTRAL)
    assert client.get("/api/admin/alert-rules", headers=auth(B01_ADM)).status_code == 403
    original = client.get("/api/admin/alert-rules", headers=h).json()
    assert [r for r in original if r["bank_id"] is None and r["channel"] is None]

    bad = [{"pct_increase": 30}, {"pct_increase": 20}]  # two default rules
    assert client.put("/api/admin/alert-rules", json=bad, headers=h).status_code == 422

    # lower the BNK_01 threshold to +1 % so the baseline forecast surely has peaks
    low = original + [{"bank_id": "BNK_01", "channel": None, "pct_increase": 1, "min_volume": 100}]
    r = client.put("/api/admin/alert-rules", json=low, headers=h)
    assert r.status_code == 200 and len(r.json()) == len(original) + 1
    try:
        first = client.post("/api/forecasts/run", json={"bank_id": "BNK_01"}, headers=auth(B01)).json()
        assert first["alerts_created"] > 0 and len(first["alerts"]) == first["alerts_created"]
        assert all(a["title"] == "Pic de volume attendu" and a["bank_id"] == "BNK_01" for a in first["alerts"])

        # the next run supersedes the open alerts of that bank
        second = client.post("/api/forecasts/run", json={"bank_id": "BNK_01"}, headers=auth(B01)).json()
        old = client.get("/api/alerts", params={"status": "remplacee"}, headers=auth(B01)).json()
        assert {a["alert_id"] for a in first["alerts"]} <= {a["alert_id"] for a in old}
        new = client.get("/api/alerts", params={"status": "nouvelle"}, headers=auth(B01)).json()
        assert {a["run_id"] for a in new} == {second["run_id"]}

        # isolation
        assert client.get("/api/alerts", params={"bank_id": "BNK_01"}, headers=auth(B02)).status_code == 403
        assert all(a["bank_id"] == "BNK_02" for a in client.get("/api/alerts", headers=auth(B02)).json())

        # ack: comment required, audited, only once, invisible to other banks
        aid = new[0]["alert_id"]
        assert client.post(f"/api/alerts/{aid}/ack", json={"comment": " "}, headers=auth(B01)).status_code == 422
        assert client.post(f"/api/alerts/{aid}/ack", json={"comment": "Vu"}, headers=auth(B02)).status_code == 404
        r = client.post(f"/api/alerts/{aid}/ack", json={"comment": "Astreinte prévenue"}, headers=auth(B01))
        assert r.status_code == 200
        assert (r.json()["status"], r.json()["ack_by"], r.json()["ack_comment"]) == (
            "prise_en_compte", B01, "Astreinte prévenue")
        assert client.post(f"/api/alerts/{aid}/ack", json={"comment": "encore"}, headers=auth(B01)).status_code == 409
        with SessionLocal() as db:
            row = db.scalar(select(AuditLog).where(AuditLog.entity_id == aid))
        assert (row.action, row.entity_type, row.actor_user_id) == ("ACK", "alert", B01)
    finally:
        r = client.put("/api/admin/alert-rules", json=original, headers=h)
        assert r.status_code == 200 and len(r.json()) == len(original)

    with SessionLocal() as db:
        assert db.scalar(select(AuditLog).where(AuditLog.action == "RULE_UPDATE")) is not None


@seeded
def test_replay_run_makes_no_alerts():
    r = client.post("/api/forecasts/run", json={"as_of": "2026-10-10T23:00:00+01:00"}, headers=auth(B01)).json()
    assert r["alerts_created"] == 0


# ---------- ML-11 calibrated trigger ----------
CALIBRATED = [1.10 / 1.30] * 168  # what ml.predict.peak_margins gives for a +10 % trigger


def test_calibrated_margin_announces_a_possible_peak_with_low_priority():
    pts = week({30: 1150.0})
    for p in pts:
        if p["channel"] == "TPE" and p["lead"] == 30:
            p["hi"] = 1480.0
    assert build_alerts(pts, BANK, [DEFAULT], []) == []  # +15 % is under the plain +30 % rule
    made = build_alerts(pts, BANK, [DEFAULT], [], CALIBRATED)
    assert len(made) == 1
    a = made[0]
    assert a["title"] == "Pic de volume attendu" and a["priority"] == "basse" and a["channel"] == "TPE"
    assert "haut de la fourchette 1 480 tx/h (+48 %)" in a["reason"] and "pic possible" in a["reason"]


def test_calibrated_margin_keeps_the_usual_text_and_priority_above_the_rule():
    made = build_alerts(week({30: 1400.0}), BANK, [DEFAULT], [], CALIBRATED)
    assert len(made) == 1 and made[0]["priority"] == "moyenne" and "pic possible" not in made[0]["reason"]


def test_margin_of_one_is_the_plain_rule():
    assert build_alerts(week({30: 1150.0}), BANK, [DEFAULT], [], [1.0] * 168) == []


def test_baseline_runs_never_get_a_margin():
    from backend.app.services.forecasting import BASELINE_MODEL, peak_margins
    assert peak_margins(BASELINE_MODEL, "2026-10-31T23:00:00+01:00") == [1.0] * 168
    assert peak_margins(None, "2026-10-31T23:00:00+01:00") == [1.0] * 168
