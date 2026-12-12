"""BE-5 — /forecasts, /forecasts/summary, POST /forecasts/run. Needs a seeded DB, skipped otherwise.
Done when: the dashboard gets 168 points + 3 cards for its bank.
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select

from backend.app.config import settings
from backend.app.db import SessionLocal, engine
from backend.app.main import app
from backend.app.models import AuditLog, ForecastRun, TransactionHourly as Tx

if "transactions_hourly" not in inspect(engine).get_table_names():
    pytest.skip("database not seeded", allow_module_level=True)

client = TestClient(app)
_tokens: dict[str, str] = {}
CENTRAL, B01, B02, B03 = "USR_ADM_00", "USR_B01_U01", "USR_B02_U01", "USR_B03_U01"


def auth(user_id: str) -> dict:
    if user_id not in _tokens:
        r = client.post("/api/auth/login", json={"user_id": user_id, "password": settings.demo_password})
        _tokens[user_id] = r.json()["access_token"]
    return {"Authorization": f"Bearer {_tokens[user_id]}"}


def test_dashboard_gets_168_points_and_3_cards():
    f = client.get("/api/forecasts", headers=auth(B01)).json()
    assert f["bank_id"] == "BNK_01" and f["channel"] == "ALL"
    assert f["run_id"].startswith("RUN_") and f["as_of"] == "2026-10-31T23:00:00+01:00"
    assert len(f["points"]) == 168
    assert [p["lead"] for p in f["points"]] == list(range(1, 169))
    assert f["points"][0]["ts"] == "2026-11-01T00:00:00+01:00"
    assert f["capacity_tx_per_hour"] == 21200
    for p in f["points"]:
        assert p["lo"] <= p["yhat"] <= p["hi"]  # every forecast has a range
        assert p["observed"] is None  # demo clock = end of data -> nothing observed yet

    s = client.get("/api/forecasts/summary", headers=auth(B01)).json()
    assert [c["horizon"] for c in s["cards"]] == ["1h", "24h", "168h"]
    assert s["cards"][0]["yhat"] == f["points"][0]["yhat"]
    assert s["cards"][2]["yhat"] == f["points"][167]["yhat"]


def test_baseline_is_value_one_week_before():
    """Seasonal naive: yhat(t) = y(t - 168h). Check one BNK_01 GAB point against the DB."""
    f = client.get("/api/forecasts", params={"channel": "GAB", "horizon": 24}, headers=auth(B01)).json()
    assert len(f["points"]) == 24
    p = f["points"][9]  # 2026-11-01T09:00
    with SessionLocal() as db:
        week_before = db.scalar(select(Tx.tx_count).where(
            Tx.bank_id == "BNK_01", Tx.channel == "GAB", Tx.ts == "2026-10-25T09:00:00+01:00"))
    assert p["baseline"] == pytest.approx(week_before)
    if f["model"].startswith("baseline"):
        assert p["yhat"] == pytest.approx(week_before)


def test_other_bank_forecast_403():
    assert client.get("/api/forecasts", params={"bank_id": "BNK_01"}, headers=auth(B02)).status_code == 403
    assert client.get("/api/forecasts/summary", params={"bank_id": "BNK_01"}, headers=auth(B02)).status_code == 403
    assert client.post("/api/forecasts/run", json={"bank_id": "BNK_01"}, headers=auth(B02)).status_code == 403


def test_chart_alerts_match_the_selected_channel_and_run():
    h = auth(B01)
    response = client.get("/api/forecasts", params={"channel": "GAB"}, headers=h)
    assert response.status_code == 200, response.text
    forecast = response.json()
    fields = ("bank_id", "channel", "start", "end", "priority", "capacity_pct")
    expected = {
        tuple(a[k] for k in fields) for a in client.get("/api/alerts", headers=h).json()
        if a["run_id"] == forecast["run_id"] and a["channel"] == "GAB" and a["status"] != "remplacee"
    }
    assert expected
    assert {tuple(a[k] for k in fields) for a in forecast["alert_windows"]} == expected


def test_central_consolidated_is_sum_of_banks():
    h = auth(CENTRAL)
    total = client.get("/api/forecasts", params={"horizon": 24}, headers=h).json()
    assert total["bank_id"] == "ALL"
    banks = [client.get("/api/forecasts", params={"bank_id": b, "horizon": 24}, headers=h).json()
             for b in ["BNK_01", "BNK_02", "BNK_03", "BNK_04", "BNK_05"]]
    # Each bank and the consolidated estimate are rounded independently to one decimal.
    tolerance = 0.05 * (len(banks) + 1)
    for i, p in enumerate(total["points"]):
        assert p["yhat"] == pytest.approx(sum(b["points"][i]["yhat"] for b in banks), abs=tolerance)
    assert total["capacity_tx_per_hour"] == sum(b["capacity_tx_per_hour"] for b in banks)


def test_run_creates_new_run_and_audit_row():
    h = auth(B02)
    before = client.get("/api/forecasts", params={"horizon": 1}, headers=h).json()["run_id"]
    r = client.post("/api/forecasts/run", json={}, headers=h)
    assert r.status_code == 200
    body = r.json()
    assert body["run_id"] > before and body["alerts_created"] == len(body["alerts"])
    assert body["created_at"].endswith("+01:00")
    assert client.get("/api/forecasts", params={"horizon": 1}, headers=h).json()["run_id"] == body["run_id"]
    with SessionLocal() as db:
        row = db.scalar(select(AuditLog).where(AuditLog.entity_id == body["run_id"]))
    assert row.action == "FORECAST_RUN" and row.entity_type == "forecast" and row.actor_user_id == B02


def test_replay_fills_observed():
    as_of = "2026-10-20T23:00:00+01:00"
    f = client.get("/api/forecasts", params={"as_of": as_of, "horizon": 48}, headers=auth(B01)).json()
    assert f["as_of"] == as_of and len(f["points"]) == 48
    assert f["points"][0]["ts"] == "2026-10-21T00:00:00+01:00"
    assert sum(p["observed"] is not None for p in f["points"]) >= 40


def test_replay_requires_a_point_in_time_catboost_checkpoint():
    r = client.get("/api/forecasts", params={"channel": "MOBILE", "as_of": "2025-05-10T23:00:00+01:00"},
                   headers=auth(B02))
    assert r.status_code == 422 and "CatBoost replay" in r.json()["detail"]


def test_as_of_after_data_end_400():
    r = client.get("/api/forecasts", params={"as_of": "2026-11-15T00:00:00+01:00"}, headers=auth(B01))
    assert r.status_code == 400


def test_start_date_and_hour_produce_full_window_across_month_end():
    h = auth(B01)
    start = {"start_date": "2026-11-29", "start_hour": 11}
    response = client.get("/api/forecasts", params=start, headers=h)
    assert response.status_code == 200, response.text
    week = response.json()
    assert week["history_cutoff"] == "2026-10-31T23:00:00+01:00"
    assert len(week["points"]) == 168
    assert week["points"][0]["ts"] == "2026-11-29T11:00:00+01:00"
    assert week["points"][-1]["ts"] == "2026-12-06T10:00:00+01:00"
    assert all(p["observed"] is None for p in week["points"])
    response = client.get("/api/forecasts", params={**start, "horizon": 24}, headers=h)
    assert response.status_code == 200, response.text
    day = response.json()
    assert day["points"] == week["points"][:24]
    assert all(a["bank_id"] == "BNK_01" for a in week["alert_windows"])
    assert day["alert_windows"] == [a for a in week["alert_windows"] if a["start"] <= day["points"][-1]["ts"]]


def test_creating_an_event_refreshes_the_dated_forecast():
    h = auth(B01)
    start = {"start_date": "2026-12-28", "start_hour": 10}
    params = {**start, "channel": "GUICHET"}
    before = client.get("/api/forecasts", params=params, headers=h)
    assert before.status_code == 200, before.text
    event = client.post("/api/events", headers=auth(CENTRAL), json={
        "title": "Fermeture test du 28 décembre",
        "category": "jour_ferie_national",
        "start": "2026-12-28T10:00:00+01:00",
        "end": "2026-12-28T16:00:00+01:00",
        "channels": ["GUICHET"],
        "impact": "eleve",
        "status": "confirme",
    })
    assert event.status_code == 201, event.text
    after = client.get("/api/forecasts", params=params, headers=h)
    assert after.status_code == 200, after.text
    before, after = before.json(), after.json()
    assert after["run_id"] != before["run_id"]
    assert len(after["points"]) == 168
    assert any(p["yhat"] > 0 for p in before["points"][:7])
    assert all(p["yhat"] == 0 for p in after["points"][:7])
    assert event.json()["event_id"] in [x["event_id"] for x in after["explanations"]]

    run = client.post("/api/forecasts/run", json=start, headers=h)
    assert run.status_code == 200, run.text
    assert run.json()["as_of"] == "2026-12-28T09:00:00+01:00"
    assert run.json()["alerts_created"] == 0


@pytest.mark.parametrize("params", [
    {"start_hour": 11},
    {"start_date": "2026-12-28", "start_hour": 24},
    {"start_date": "2026-12-28", "as_of": "2026-10-31T23:00:00+01:00"},
])
def test_forecast_rejects_invalid_start_parameters(params):
    response = client.get("/api/forecasts", params=params, headers=auth(B01))
    assert response.status_code == 422


def test_parallel_first_requests_create_one_run():
    """The dashboard calls /forecasts and /forecasts/summary at the same time; with no run yet, both must
    succeed and share one new run (used to fail with UNIQUE constraint failed: forecast_runs.run_id)."""
    from concurrent.futures import ThreadPoolExecutor

    as_of = "2026-10-30T05:00:00+01:00"  # a replay origin no other test uses
    h = auth(B03)
    paths = ["/api/forecasts", "/api/forecasts/summary"] * 4
    with ThreadPoolExecutor(max_workers=8) as pool:
        codes = list(pool.map(lambda p: client.get(p, params={"as_of": as_of}, headers=h).status_code, paths))
    assert codes == [200] * len(paths)
    with SessionLocal() as db:
        runs = db.scalars(select(ForecastRun).where(ForecastRun.as_of == as_of, ForecastRun.bank_ids == "BNK_03"))
        assert len(list(runs)) == 1
