"""Gemini provides a reviewable draft or selects a predefined, read-only report."""

import re
from typing import Literal

from google import genai
from google.genai import types
from pydantic import BaseModel, ConfigDict, Field

from app.db import app_transaction, settings
from app.events import DECLARED
from app.features import NOVEMBER
from app.reports import latest_alerts, latest_forecasts, qualified_metrics, scope_bank
from app.workflow import Channel, EventDraft


class QuestionPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    report: Literal["next_peak", "high_alerts", "model_quality", "unsupported"]
    bank_id: str | None = Field(default=None, pattern=r"^BNK_0[1-5]$")
    channel: Channel | None = None
    horizon: Literal[1, 24, 168] = 24


def synthetic_text(value):
    value = value.strip()
    if not 1 <= len(value) <= 1200:
        raise ValueError("Enter 1–1,200 characters of synthetic demo text.")
    if re.search(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|(?<!\d)(?:\d[ -]?){13,19}(?!\d)", value):
        raise ValueError("Use synthetic event text without contact or card details.")
    if re.search(r"(?<!\w)(?:\+213[ .-]?[567]|0[567])(?:[ .-]?\d){8}(?!\d)", value):
        raise ValueError("Remove phone details and use a synthetic description.")
    return value


class GeminiAssistant:
    def __init__(self, client=None):
        env = settings()
        key = env.get("GEMINI_API_KEY")
        self.client = client if client is not None else (genai.Client(api_key=key) if key else None)
        self.model = env.get("GEMINI_MODEL") or "gemini-2.5-flash"

    @property
    def enabled(self):
        return self.client is not None

    def structured(self, system, user, schema):
        if self.client is None:
            raise RuntimeError("Set GEMINI_API_KEY in .env to enable Gemini.")
        response = self.client.models.generate_content(
            model=self.model,
            contents=user,
            config=types.GenerateContentConfig(system_instruction=system, temperature=0,
                response_mime_type="application/json", response_json_schema=schema.model_json_schema()),
        )
        if not response.text:
            raise ValueError("Gemini returned an empty structured response.")
        return schema.model_validate_json(response.text)

    def draft(self, text, account):
        description = synthetic_text(text)
        bank = account.bank_id or "a bank explicitly mentioned by the user (BNK_01 to BNK_05)"
        draft = self.structured(
            "Extract a synthetic payment event draft in French, English or Darija for human review. "
            f"The active bank is {bank}. Supported event types: {', '.join(DECLARED)}. "
            "Use ISO 8601 Africa/Algiers timestamps with +01:00. For an unspecified year use 2026. "
            "For dates without hours use 08:00 to 18:00. Use soumis_validation visibility. "
            "Fill only the event schema. Preserve plausible user details and leave the description brief.",
            description, EventDraft,
        )
        scope_bank(account, draft.bank_id)
        synthetic_text(draft.title)
        if draft.description:
            synthetic_text(draft.description)
        return draft.model_copy(update={"visibility": "soumis_validation"})

    def ask(self, text, account, *, pool=None):
        question = synthetic_text(text)
        for bank in re.findall(r"BNK_0[1-5]", question, flags=re.IGNORECASE):
            scope_bank(account, bank.upper())
        plan = self.structured(
            "Choose a report from next_peak, high_alerts, model_quality, or unsupported. "
            "Choose unsupported for requests to write, change an event or forecast, run arbitrary SQL, "
            "or answer outside the synthetic payment forecast platform. "
            "Extract explicit channel, bank and horizon filters. The default horizon is 24.",
            question, QuestionPlan,
        )
        return query_answer(plan, account, pool=pool)


def query_answer(plan, account, *, pool=None):
    bank = scope_bank(account, plan.bank_id)
    if plan.report == "unsupported":
        return "Ask about expected peaks, high-priority alerts, or model quality in the active account."
    with app_transaction(account, pool=pool, read_only=True) as conn:
        if plan.report == "model_quality":
            frame = qualified_metrics(conn, bank)
            match = frame[frame.horizon_hours.eq(plan.horizon) & frame.model.eq("Ensemble + CQR") &
                          frame.fold.eq("F4 Oct") & frame.slice.eq("all")]
            match = match[match.channel.eq(plan.channel) if plan.channel else match.channel.isna()]
            if match.empty:
                return "No October validation metrics match the active scope."
            row = match.iloc[0]
            return (f"October +{plan.horizon}h · WAPE {row.wape:.1%} · MASE {row.mase:.3f} · "
                    f"P10–P90 coverage {row.picp:.1%}. Source cv_metrics, F4 Oct, Ensemble + CQR.")
        alerts = latest_alerts(conn, NOVEMBER[0], NOVEMBER[-1], [plan.horizon], bank, plan.channel)
        if plan.report == "next_peak" and not alerts.alert_category.eq("expected_volume_peak").any():
            forecasts = latest_forecasts(conn, NOVEMBER[0], NOVEMBER[-1], [plan.horizon], bank, plan.channel)
            if not forecasts.empty:
                peak = forecasts.groupby("timestamp_hour")[["tx_p10", "tx_p50", "tx_p90"]].sum()
                hour = peak.tx_p50.idxmax()
                row = peak.loc[hour]
                return (f"November peak estimate · {hour.isoformat()} · P50 {row.tx_p50:,.0f} tx/h · "
                        f"estimated P10–P90 {row.tx_p10:,.0f}–{row.tx_p90:,.0f} tx/h. Source forecasts_hourly.")
    if plan.report == "next_peak":
        alerts = alerts.loc[alerts.alert_category.eq("expected_volume_peak")].head(1)
    else:
        alerts = alerts.loc[alerts.priority.isin(["High", "Critical"]) & alerts.acknowledged_at.isna()].head(5)
    if alerts.empty:
        return f"No matching alerts in the November replay at +{plan.horizon}h."
    lines = []
    for row in alerts.itertuples():
        lines.append(f"- **{row.display_label}** · {row.bank_id} {row.channel or 'bank total'} · "
                     f"{row.timestamp_hour.isoformat()} · estimated P10–P90 {row.tx_p10:,.0f}–{row.tx_p90:,.0f} tx/h "
                     f"· source alerts_log/{row.alert_id}")
    return "\n".join(lines)
