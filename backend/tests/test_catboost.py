"""CatBoost ensemble (FORECAST_MODEL=catboost): the second model, switchable with LightGBM.
Checks the challenge rules on its output: 168 h x 5 channels, a range around every value, +01:00 times,
GUICHET closed = 0, an approved event of bank X raises only X's forecast on its own hours, pending = scenario
only, rejected never counts, replays fall back to LightGBM, /model/metrics describes the model served.
Runs on the test DB (conftest.py). Skipped when catboost or the model files are missing.
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect

from backend.app.config import settings
from backend.app.db import engine
from backend.app.main import app

if "events" not in inspect(engine).get_table_names():
    pytest.skip("database not seeded", allow_module_level=True)
pytest.importorskip("catboost")
cb = pytest.importorskip("ml_catboost.model")
try:
    cb._models()
except cb.CatBoostUnavailable as exc:
    pytest.skip(f"CatBoost ensemble files missing: {exc}", allow_module_level=True)

client = TestClient(app)
CENTRAL, B01, B02 = "USR_ADM_00", "USR_B01_U01", "USR_B02_U01"
_tokens: dict[str, str] = {}


@pytest.fixture(autouse=True, scope="module")
def use_catboost():
    previous = settings.forecast_model
    settings.forecast_model = "catboost"
    yield
    settings.forecast_model = previous


def auth(user_id: str) -> dict:
    if user_id not in _tokens:
        r = client.post("/api/auth/login", json={"user_id": user_id, "password": settings.demo_password})
        _tokens[user_id] = r.json()["access_token"]
    return {"Authorization": f"Bearer {_tokens[user_id]}"}


def run(bank_id: str | None = None) -> None:
    r = client.post("/api/forecasts/run", json={"bank_id": bank_id} if bank_id else {}, headers=auth(CENTRAL))
    assert r.status_code == 200, r.text


def forecast(user_id: str, **params) -> dict:
    r = client.get("/api/forecasts", params=params, headers=auth(user_id))
    assert r.status_code == 200, r.text
    return r.json()


def window(points: list[dict], start: str, end: str) -> list[dict]:
    return [p for p in points if start <= p["ts"] <= end]


def free_day(channel: str = "ECOMMERCE") -> tuple[str, str]:
    """A 10:00-22:00 slot with no other BNK_01 declared event, so the effect measured is this test's only.
    Searched from the END of the week: test_ml_integration picks its day from the start at collection time."""
    from sqlalchemy import select

    from backend.app.db import SessionLocal
    from backend.app.models import Event

    with SessionLocal() as db:
        taken = db.execute(select(Event.start, Event.end).where(
            Event.source == "declared", Event.bank_id == "BNK_01")).all()
    for day in range(7, 1, -1):
        start, end = f"2026-11-{day:02d}T10:00:00+01:00", f"2026-11-{day:02d}T22:00:00+01:00"
        if not any(s <= end and e >= start for s, e in taken):
            return start, end
    pytest.skip("no free day for BNK_01 in the forecast week: reseed the database")


def declare(start: str, end: str, title: str) -> str:
    r = client.post("/api/events", headers=auth(B01), json={
        "title": title, "category": "billetterie_en_ligne", "start": start, "end": end,
        "channels": ["ECOMMERCE"], "impact": "eleve", "visibility": "soumis_validation"})
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "en_attente"
    return r.json()["event_id"]


def test_output_follows_the_contract():
    run()
    f = forecast(B01, channel="ALL")
    assert f["model"] == cb.MODEL_VERSION
    pts = forecast(B01, channel="GUICHET")["points"]
    assert len(f["points"]) == 168 and [p["lead"] for p in f["points"]] == list(range(1, 169))
    assert f["points"][0]["ts"] == "2026-11-01T00:00:00+01:00"
    assert all(p["ts"].endswith("+01:00") for p in f["points"])
    assert all(p["lo"] <= p["yhat"] <= p["hi"] for p in f["points"])           # a range around every value
    friday_noon = next(p for p in pts if p["ts"] == "2026-11-06T12:00:00+01:00")
    assert friday_noon["yhat"] == 0 and friday_noon["hi"] == 0                  # GUICHET closed on Friday


def test_pending_is_scenario_only_then_approval_raises_own_bank_only():
    start, end = free_day()
    run()
    original = forecast(B01, channel="ECOMMERCE")["points"]
    before = sum(p["yhat"] for p in window(original, start, end))
    other = [p["yhat"] for p in forecast(B02)["points"]]
    event_id = declare(start, end, "Test CatBoost billetterie")

    run("BNK_01")  # pending: the official curve does not move, only "si approuvé"
    pending = forecast(B01, channel="ECOMMERCE", scenario=True)
    hours = window(pending["points"], start, end)
    assert sum(p["yhat"] for p in hours) == pytest.approx(before, rel=1e-6)
    assert sum(p["scenario_yhat"] for p in hours) > before * 1.2
    assert event_id not in [x["event_id"] for x in forecast(B01)["explanations"]]

    res = client.get(f"/api/events/{event_id}/approval-preview", headers=auth(CENTRAL))
    assert res.status_code == 200, res.text
    preview = res.json()["points"]
    assert [p["yhat"] for p in preview] == [p["yhat"] for p in pending["points"]]

    r = client.post(f"/api/events/{event_id}/approve", json={}, headers=auth(CENTRAL))
    assert r.status_code == 200, r.text
    run("BNK_01")
    approved = forecast(B01, channel="ECOMMERCE")
    assert approved["model"] == cb.MODEL_VERSION
    assert [p["scenario_yhat"] for p in preview] == [p["yhat"] for p in approved["points"]]
    assert sum(p["yhat"] for p in window(approved["points"], start, end)) > before * 1.2
    effect = next(x for x in approved["explanations"] if x["event_id"] == event_id)
    assert effect["effect_pct"] > 20 and effect["effect_lo_pct"] < effect["effect_pct"] < effect["effect_hi_pct"]

    res = client.get(f"/api/events/{event_id}/what-if", params={"action": "remove"}, headers=auth(B01))
    assert res.status_code == 200, res.text
    removal = res.json()["points"]
    assert [p["yhat"] for p in removal] == [p["yhat"] for p in approved["points"]]
    assert [p["scenario_yhat"] for p in removal] == [p["yhat"] for p in original]

    run("BNK_02")  # another bank never sees nor uses BNK_01's declaration
    assert [p["yhat"] for p in forecast(B02)["points"]] == pytest.approx(other)
    assert event_id not in [x["event_id"] for x in forecast(B02)["explanations"]]


def test_rejected_event_never_counts():
    start, end = free_day()
    run("BNK_01")
    before = sum(p["yhat"] for p in window(forecast(B01, channel="ECOMMERCE")["points"], start, end))
    event_id = declare(start, end, "Test CatBoost rejet")
    r = client.post(f"/api/events/{event_id}/reject", json={"comment": "test"}, headers=auth(CENTRAL))
    assert r.status_code == 200, r.text
    run("BNK_01")
    after = forecast(B01, channel="ECOMMERCE", scenario=True)
    assert sum(p["yhat"] for p in window(after["points"], start, end)) == pytest.approx(before, rel=1e-6)
    assert event_id not in [x["event_id"] for x in after["explanations"]]


def test_replay_uses_the_october_checkpoint_then_falls_back():
    f = forecast(B01, as_of="2026-10-24T23:00:00+01:00", channel="ALL")
    assert f["model"] == cb.REPLAY_VERSION and len(f["points"]) == 168
    assert f["points"][0]["ts"] == "2026-10-25T00:00:00+01:00"
    observed = [p for p in f["points"] if p["observed"] is not None]
    assert len(observed) == 168 and all(p["lo"] <= p["yhat"] <= p["hi"] for p in f["points"])
    wape = sum(abs(p["yhat"] - p["observed"]) for p in observed) / sum(p["observed"] for p in observed)
    assert wape < 0.25                                    # a real forecast of that week, not a copy of it
    assert forecast(B01, as_of="2026-10-24T23:00:00+01:00")["run_id"] == f["run_id"]   # computed once
    old = forecast(B01, as_of="2026-09-01T23:00:00+01:00")  # before the checkpoint's training end
    assert not old["model"].startswith("catboost") and len(old["points"]) == 168


def test_model_metrics_describe_the_model_served():
    m = client.get("/api/model/metrics", headers=auth(B01)).json()
    assert m["stage"] == "catboost_ensemble"
    for h in m["horizons"]:
        assert h["selected"] == "catboost"
        assert h["model"]["wape"] < h["baseline"]["wape"]   # served only because it beats the baseline
        assert 0 <= h["peak_recall"]["model"] <= 1 and 0 <= h["false_alarm_rate"]["model"] <= 1


def test_switching_the_model_recomputes_on_next_view():
    settings.forecast_model = "lightgbm"
    try:
        run("BNK_01")
        assert not forecast(B01)["model"].startswith("catboost")
    finally:
        settings.forecast_model = "catboost"
    assert forecast(B01)["model"] == cb.MODEL_VERSION   # no manual run needed after the switch
    run_id = forecast(B01)["run_id"]
    assert forecast(B01)["run_id"] == run_id            # and no extra run once it is up to date
