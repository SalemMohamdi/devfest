"""Exercise the assistant with simulated provider responses and the synthetic database."""
import json
from datetime import timedelta
from functools import lru_cache

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.config import Settings, settings
from backend.app.db import SessionLocal, engine, get_db
from backend.app.main import app
from backend.app.models import Alert, AuditLog, Event, ForecastPoint, ForecastRun
from backend.app.services import assistant_data, assistant_provider, forecasting
from backend.app.timeutil import to_iso

client = TestClient(app)
CENTRAL, BANK = "USR_ADM_00", "USR_B01_U01"


@lru_cache
def auth(user_id):
    response = client.post("/api/auth/login", json={"user_id": user_id, "password": settings.demo_password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def counts(connection=None):
    if connection is None:
        with SessionLocal() as db:
            return counts(db)
    return [connection.scalar(select(func.count()).select_from(table))
            for table in (Event, ForecastRun, ForecastPoint, Alert, AuditLog)]


@pytest.fixture
def groq(monkeypatch):
    calls = []
    stub = {"intent": {"action": "next_peak"}, "status": 200}
    monkeypatch.setattr(settings, "demo_mode", True)
    monkeypatch.setattr(settings, "assistant_provider", "groq")
    monkeypatch.setattr(settings, "groq_api_key", SecretStr("test-double"))
    monkeypatch.setattr(settings, "groq_model", "openai/gpt-oss-120b")

    def post(url, **kwargs):
        calls.append((url, kwargs))
        return httpx.Response(
            stub["status"], request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": json.dumps(stub["intent"])}}]},
        )

    monkeypatch.setattr(assistant_provider.httpx, "post", post)
    return stub, calls


@pytest.fixture
def gemini(monkeypatch):
    calls = []
    stub = {"intent": {"action": "next_peak"}, "status": 200, "finish_reason": "STOP"}
    monkeypatch.setattr(settings, "demo_mode", True)
    monkeypatch.setattr(settings, "assistant_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", SecretStr("gemini-test-double"))
    monkeypatch.setattr(settings, "gemini_model", "gemini-3.5-flash-lite")

    def post(url, **kwargs):
        calls.append((url, kwargs))
        body = stub.get("error") or {"candidates": [{
            "finishReason": stub["finish_reason"],
            "content": {"parts": [
                {"text": "Internal reasoning", "thought": True},
                {"text": json.dumps(stub["intent"])},
            ]},
        }]}
        return httpx.Response(stub["status"], request=httpx.Request("POST", url), json=body)

    monkeypatch.setattr(assistant_provider.httpx, "post", post)
    return stub, calls


def ask(question, user=CENTRAL, **scope):
    return client.post("/api/assistant/ask", json={"question": question, **scope}, headers=auth(user))


@pytest.fixture
def peak_forecasts(monkeypatch):
    """A TPE peak at each bank, hidden in totals by normal GAB volumes."""
    monkeypatch.setattr(settings, "as_of", "2026-10-12T12:00:00+01:00")
    monkeypatch.setattr(settings, "forecast_model", "baseline")

    def calculate(db, banks, origin, rules):
        rows = []
        for bank in banks:
            peak_lead = {"BNK_01": 2, "BNK_02": 1}.get(bank.bank_id)
            for lead in (1, 2):
                for channel, normal in (("TPE", 100), ("GAB", 1000)):
                    volume = 150 if channel == "TPE" and lead == peak_lead else normal
                    rows.append({
                        "bank_id": bank.bank_id, "channel": channel, "ts": to_iso(origin + timedelta(hours=lead)),
                        "lead": lead, "yhat": volume, "lo": volume * .85, "hi": volume * 1.15,
                        "normal": normal, "baseline": normal, "scenario_yhat": None,
                    })
        return rows, [], forecasting.BASELINE_MODEL

    monkeypatch.setattr(forecasting, "calculate_forecast", calculate)
    with engine.connect() as connection, connection.begin() as transaction:
        def get_test_db():
            with Session(bind=connection, join_transaction_mode="rollback_only") as db:
                yield db

        monkeypatch.setitem(app.dependency_overrides, get_db, get_test_db)
        yield connection
        transaction.rollback()


def test_next_peak_uses_the_bells_alerts_even_when_the_total_has_no_peak(groq, peak_forecasts):
    run = client.post("/api/forecasts/run", json={}, headers=auth(CENTRAL))
    assert run.status_code == 200, run.text
    run_id = run.json()["run_id"]
    forecast = client.get("/api/forecasts", params={"horizon": 2}, headers=auth(CENTRAL))
    assert forecast.status_code == 200
    assert len(forecast.json()["points"]) == 2
    assert all(not point["is_peak"] for point in forecast.json()["points"])
    before = counts(peak_forecasts)

    for user, expected_bank in ((CENTRAL, "BNK_02"), (BANK, "BNK_01")):
        headers = auth(user)
        notifications = client.get("/api/alerts", params={"status": "nouvelle"}, headers=headers).json()
        current = [alert for alert in notifications if alert["run_id"] == run_id]
        first = min(current, key=lambda alert: alert["start"])
        assert first["bank_id"] == expected_bank
        result = ask("Quel est le prochain pic prévu ?", user).json()
        assert result["status"] == "ok"
        assert result["sources"][0] == {"type": "alert", "id": first["alert_id"], "bank_id": expected_bank}
        assert result["reference"] == {"type": "alert", "id": first["alert_id"]}
        assert f"{expected_bank} · TPE" in result["answer"]
        assert "150 tx/h" in result["answer"]

    stub, _ = groq
    assert ask("Quel est le prochain pic GAB ?", BANK, channel="GAB").json()["status"] == "no_peak"
    stub["intent"] = {"action": "next_peak", "hours": 1}
    assert ask("Un pic dans la prochaine heure ?", BANK).json()["status"] == "no_peak"
    assert counts(peak_forecasts) == before

    response = client.post(f"/api/alerts/{first['alert_id']}/ack", headers=auth(BANK), json={"comment": "Vérifié"})
    assert response.status_code == 200
    stub["intent"] = {"action": "next_peak"}
    acknowledged = ask("Quel est le prochain pic prévu ?", BANK).json()
    assert acknowledged["reference"]["id"] == first["alert_id"]
    assert "Prise en compte" in acknowledged["answer"]


def test_next_peak_preview_uses_the_alert_rules_without_saving_a_run(groq, peak_forecasts):
    before = counts(peak_forecasts)
    result = ask("Quel est le prochain pic prévu ?", BANK).json()
    assert result["status"] == "ok"
    assert "BNK_01 · TPE" in result["answer"]
    assert result["sources"][0]["type"] == "forecast"
    assert result["sources"][0]["calculated"]
    assert "reference" not in result
    assert counts(peak_forecasts) == before


def test_gemini_is_selected_and_keeps_peak_answers_grounded(gemini, peak_forecasts):
    _, calls = gemini
    status = client.get("/api/assistant/status", headers=auth(BANK))
    assert status.json() == {"status": "ready", "provider": "gemini", "model": "gemini-3.5-flash-lite"}
    before = counts(peak_forecasts)
    result = ask("Quel est le prochain pic prévu ?", BANK).json()
    assert result["status"] == "ok"
    assert "BNK_01 · TPE" in result["answer"]
    assert result["sources"][0]["type"] == "forecast"
    assert counts(peak_forecasts) == before

    [(url, request)] = calls
    assert url == "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent"
    assert request["headers"] == {"x-goog-api-key": "gemini-test-double"}
    payload = request["json"]
    assert payload["generationConfig"]["responseMimeType"] == "application/json"
    assert payload["generationConfig"]["responseJsonSchema"] == assistant_provider.Intent.model_json_schema()
    message = json.loads(payload["contents"][0]["parts"][0]["text"])
    assert list(message["platform"]["banks"]) == ["BNK_01"]
    assert "tools" not in payload
    assert "gemini-test-double" not in str(payload)


def test_gemini_failures_do_not_switch_to_groq(gemini, monkeypatch):
    stub, calls = gemini
    monkeypatch.setattr(settings, "groq_api_key", SecretStr("other-provider"))
    stub.update(status=400, error={"error": {"details": [{"reason": "API_KEY_INVALID"}]}})
    assert ask("Prochain pic ?", BANK).status_code == 503
    stub.update(status=403, error={"error": {"message": "The Gemini API free tier is not available for this project."}})
    billing = ask("Prochain pic ?", BANK)
    assert billing.status_code == 503
    assert "niveau gratuit" in billing.json()["detail"]
    stub.update(status=429, error=None)
    assert ask("Prochain pic ?", BANK).status_code == 429
    stub.update(status=200, finish_reason="MAX_TOKENS")
    assert ask("Prochain pic ?", BANK).status_code == 502
    assert len(calls) == 4
    assert all(url.startswith("https://generativelanguage.googleapis.com/") for url, _ in calls)

    monkeypatch.setattr(settings, "gemini_api_key", SecretStr(""))
    assert client.get("/api/assistant/status", headers=auth(BANK)).json()["status"] == "not_configured"
    response = ask("Prochain pic ?", BANK)
    assert response.status_code == 503
    assert "GEMINI_API_KEY" in response.json()["detail"]
    assert len(calls) == 4


def test_gemini_draft_and_scenario_use_the_existing_read_only_routes(gemini, monkeypatch):
    stub, calls = gemini
    monkeypatch.setattr(settings, "forecast_model", "lightgbm")
    before = counts()
    stub["intent"] = {"action": "draft_event", "draft": {"title": "Campagne AADL", "estimated_date": True}}
    draft = client.post("/api/assistant/parse-event", headers=auth(BANK), json={
        "text": "Prépare un brouillon de campagne AADL vers le 15.",
    })
    assert draft.status_code == 200, draft.text
    assert draft.json()["draft"]["start"] is None
    assert draft.json()["draft"]["date_status"] == "estime"
    assert json.loads(calls[0][1]["json"]["contents"][0]["parts"][0]["text"])["draft_only"]

    stub["intent"] = {"action": "what_if", "event_ref": "CAL_0010", "scenario": "remove"}
    plan = ask("Et si on retirait CAL_0010 ?", BANK).json()
    assert plan["status"] == "scenario"
    scenario = plan["scenario"]
    preview = client.get(f"/api/events/{scenario['event']['event_id']}/what-if", headers=auth(BANK),
                         params={"action": scenario["action"], "bank_id": scenario["bank_id"]})
    assert preview.status_code == 200, preview.text
    assert any(point["yhat"] != point["scenario_yhat"] for point in preview.json()["points"])
    assert counts() == before


def test_assistant_requires_auth_and_demo_key(groq, monkeypatch):
    _, calls = groq
    assert client.post("/api/assistant/ask", json={"question": "Prochain pic ?"}).status_code == 401
    assert client.get("/api/assistant/status", headers=auth(BANK)).json() == {
        "status": "ready", "provider": "groq", "model": "openai/gpt-oss-120b",
    }
    monkeypatch.setattr(settings, "groq_api_key", SecretStr(""))
    assert ask("Prochain pic ?", BANK).status_code == 503
    monkeypatch.setattr(settings, "demo_mode", False)
    assert client.get("/api/assistant/status", headers=auth(BANK)).json()["status"] == "demo_only"
    assert not calls


def test_provider_contract_and_bank_isolation(groq):
    stub, calls = groq
    stub["intent"] = {"action": "next_peak", "bank_id": "BNK_02"}
    assert ask("Prochain pic ?", BANK).status_code == 403
    assert ask("Prochain pic pour BNK_02 ?", BANK).status_code == 403
    assert len(calls) == 1
    url, request = calls[0]
    assert url == "https://api.groq.com/openai/v1/chat/completions"
    assert request["headers"]["Authorization"] == "Bearer test-double"
    assert request["json"]["model"] == "openai/gpt-oss-120b"
    assert request["json"]["response_format"] == {"type": "json_object"}
    payload = json.loads(request["json"]["messages"][-1]["content"])
    assert payload["question"] == "Prochain pic ?"
    assert list(payload["platform"]["banks"]) == ["BNK_01"]
    assert request["json"].get("tools") is None
    assert "test-double" not in str(request["json"])


def test_provider_errors_keep_the_app_session(groq):
    stub, _ = groq
    stub["status"] = 401
    assert ask("Prochain pic ?", BANK).status_code == 503
    stub["status"] = 429
    assert ask("Prochain pic ?", BANK).status_code == 429
    stub["status"] = 200
    stub["intent"] = {"action": "publish_event", "event_ref": "DEC_0043"}
    assert ask("Publie cet événement.", BANK).status_code == 502


def test_approximate_draft_supplies_review_fields_without_writing(groq):
    stub, _ = groq
    stub["intent"] = {"action": "draft_event", "draft": {
        "title": "Campagne de paiement AADL", "category": "tranche_aadl",
        "start": "2026-11-15T10:00:00+01:00", "end": "2026-11-15T18:00:00+01:00",
    }}
    before = counts()
    response = client.post("/api/assistant/parse-event", headers=auth(CENTRAL), json={
        "text": "Campagne de paiement AADL vers le 15, à confirmer",
    })
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "draft"
    assert result["draft"]["status"] == "estime"
    assert result["draft"]["start"] is result["draft"]["end"] is None
    assert result["draft"]["category"] is None  # tranche_aadl applies only to bank declarations
    assert result["warnings"]
    assert counts() == before


def test_draft_checks_visible_declaration_conflicts(groq):
    stub, _ = groq
    stub["intent"] = {"action": "draft_event", "draft": {
        "title": "Campagne test", "category": "billetterie_en_ligne",
        "start": "2026-11-05T10:00:00+01:00", "end": "2026-11-05T19:00:00+01:00",
        "channels": ["ECOMMERCE"], "impact": "eleve",
    }}
    before = counts()
    result = ask("Prépare un brouillon pour le 5 novembre, de 10h à 19h, E-commerce, impact élevé.",
                 bank_id="BNK_04").json()
    assert result["draft"]["category"] is None
    assert "DEC_0043" in [event["event_id"] for event in result["overlaps"]]
    assert counts() == before


def test_assistant_approval_preview_respects_visibility_and_uses_changed_impact(groq, monkeypatch):
    stub, _ = groq
    stub["intent"] = {"action": "what_if", "event_ref": "DEC_0043", "scenario": "approve", "impact": "eleve"}
    assert ask("Et si on approuvait DEC_0043 ?", BANK).json()["status"] == "unavailable"

    plan = ask("Et si on approuvait DEC_0043 avec un impact élevé ?").json()
    assert plan["scenario"]["bank_id"] == "BNK_04"
    assert plan["scenario"]["impact"] == "eleve"
    assert plan["scenario"]["event"]["impact"] == "faible"

    runs = []
    original = forecasting._forecast_comparison

    def compare(*args):
        runs.append(args[-1].copy())
        return original(*args)

    monkeypatch.setattr(forecasting, "_forecast_comparison", compare)
    before = counts()
    url = "/api/events/DEC_0043/approval-preview"
    assert client.get(url, headers=auth(BANK)).status_code == 404
    normal = client.get(url, headers=auth(CENTRAL))
    alternate = client.get(url, params={"impact": "eleve"}, headers=auth(CENTRAL))
    assert normal.status_code == alternate.status_code == 200
    assert normal.json()["points"] and alternate.json()["points"]
    assert runs[1]["impact"] == "eleve"
    assert normal.json()["points"][0]["yhat"] == alternate.json()["points"][0]["yhat"]
    assert counts() == before


def test_catboost_live_explanation_reconciles_read_only(groq, monkeypatch):
    pytest.importorskip("catboost")
    stub, _ = groq
    monkeypatch.setattr(settings, "forecast_model", "catboost")
    monkeypatch.setattr(assistant_data, "saved_runs", lambda *args: {})
    stub["intent"] = {"action": "explain_forecast"}
    before = counts()
    response = ask("Explique les prévisions à +1 h, +24 h et +168 h.", BANK, channel="GAB")
    assert response.status_code == 200, response.text
    result = response.json()
    assert [hour["lead_hours"] for hour in result["hours"]] == [1, 24, 168]
    for hour in result["hours"]:
        assert hour["range"]["lo"] <= hour["yhat"] <= hour["range"]["hi"]
        assert hour["evaluation"]["coverage_pct"] > 0
        assert hour["attribution"]["status"] == "ok"
        contribution_total = sum(hour["attribution"]["breakdown"].values())
        assert contribution_total == pytest.approx(hour["yhat"], abs=0.051)
        assert hour["attribution"]["top_drivers"]
    assert result["sources"][0]["calculated"]
    assert any("hour_share_pct" in effect for hour in result["hours"] for effect in hour["event_effects"])
    assert counts() == before


def test_replay_and_past_comparison_use_platform_observations(groq, monkeypatch):
    stub, _ = groq
    monkeypatch.setattr(settings, "forecast_model", "baseline")
    before = counts()
    stub["intent"] = {"action": "explain_deviation", "at": "2026-10-28T17:00:00+01:00"}
    replay = ask("Explique l’écart le 28 octobre à 17 h.", BANK, channel="GAB").json()
    assert replay["status"] in ("ok", "no_deviation")
    assert replay["deviation"]["observed"] is not None
    assert replay["sources"][0]["bank_id"] == "BNK_01"

    stub["intent"] = {"action": "compare_event", "event_ref": "CAL_0010"}
    comparison = ask("Compare CAL_0010 à la même période l’an dernier.", BANK, channel="GAB").json()
    assert comparison["comparison"]["matched_hours"] > 0
    assert any(source["type"] == "history" for source in comparison["sources"])
    assert counts() == before


def test_uppercase_catboost_setting_is_normalized():
    assert Settings(forecast_model=" CatBoost ").forecast_model == "catboost"
