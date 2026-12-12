"""Pydantic request/response shapes (ARCHITECTURE.md §7). JSON keys are snake_case."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


# ---------- auth (§7.1) ----------
class LoginIn(BaseModel):
    user_id: str = Field(min_length=1, max_length=20, examples=["USR_B01_U01"])
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    """Public view of a user. Never contains the password hash or the email."""
    model_config = ConfigDict(from_attributes=True)

    user_id: str
    role: str  # central_admin | bank_admin | bank_user
    bank_id: str | None  # None for central_admin
    full_name: str


class LoginOut(BaseModel):
    access_token: str
    user: UserOut


# ---------- reference (§7.1) ----------
class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    label_fr: str
    effect_group: str


class MetaOut(BaseModel):
    as_of: str
    channels: list[str]
    categories: list[CategoryOut]
    statuses: dict[str, list[str]]
    impacts: list[str]
    horizons: list[str]


class BankOut(BaseModel):
    bank_id: str
    name: str
    capacity_tx_per_hour: int
    launches: dict[str, str]  # channel -> ISO timestamp of the channel launch


# ---------- history (§7.2) ----------
class HistoryPoint(BaseModel):
    ts: str
    value: float | None  # None = feed gap (missing data), never 0


class HistoryOut(BaseModel):
    bank_id: str  # "ALL" = consolidated total (central admin)
    channel: str
    freq: str
    points: list[HistoryPoint]


# ---------- forecasts (§7.2) ----------
class ForecastPointOut(BaseModel):
    ts: str
    lead: int  # hours after as_of (1..168)
    yhat: float
    lo: float  # 80 % band (estimate, not a certainty)
    hi: float
    baseline: float | None
    normal: float | None  # usual level = mean of the same hour-of-week over the last 4 weeks
    observed: float | None  # filled in replay mode (as_of in the past); null = future or feed gap
    is_peak: bool
    scenario_yhat: float | None  # "if approved" curve (scenario=true)
    alert_series: int = 0  # bank x channel series of this total that reach the alert rule at this hour


class ForecastOut(BaseModel):
    run_id: str | None
    as_of: str
    model: str
    bank_id: str
    channel: str
    points: list[ForecastPointOut]
    explanations: list[dict]  # [{event_id, title, status, effect_pct, effect_lo_pct, effect_hi_pct, start, end, note}]
    capacity_tx_per_hour: int | None


class NextPeak(BaseModel):
    ts: str
    yhat: float


class SummaryCard(BaseModel):
    horizon: str  # 1h | 24h | 168h
    yhat: float | None
    lo: float | None
    hi: float | None
    normal: float | None
    pct_vs_normal: float | None
    next_peak: NextPeak | None


class SummaryOut(BaseModel):
    as_of: str
    bank_id: str
    cards: list[SummaryCard]


class RunIn(BaseModel):
    bank_id: str | None = None  # default: own bank (bank roles) / all banks (central admin)
    as_of: str | None = None  # default: AS_OF demo clock. Earlier = replay


class RunOut(BaseModel):
    run_id: str
    as_of: str
    created_at: str
    alerts_created: int
    alerts: list["AlertOut"]  # new "Pic de volume attendu" alerts of this run


# ---------- events (§7.3) ----------
class ForecastComparisonPoint(BaseModel):
    ts: str
    lead: int
    yhat: float
    scenario_yhat: float


class ForecastComparisonOut(BaseModel):
    as_of: str
    bank_id: str
    channels: list[str]
    fallback: bool
    points: list[ForecastComparisonPoint]


class ApprovalPreviewOut(ForecastComparisonOut):
    window: tuple[str, str] | None  # inclusive event hours within the forecast horizon
    phases: dict[Literal["before", "during", "after"], tuple[str, str]]


class CalendarWhatIfOut(ForecastComparisonOut):
    scenario_period: tuple[str, str] | None  # declared dates of the hypothetical event, null on removal


class EventIn(BaseModel):
    """POST /events. bank_id comes from the logged-in user, never from the body.
    status/confidence: central admin only (calendar events)."""
    title: str = Field(min_length=3, max_length=200)
    category: str
    start: str
    end: str
    scope: str = Field("national", max_length=120)
    channels: list[str] = Field(min_length=1)
    impact: str  # faible | moyen | eleve
    description: str = Field("", max_length=2000)
    source_comment: str = Field("", max_length=1000)
    visibility: str = "soumis_validation"  # publie_immediatement | soumis_validation | organisation_uniquement
    confidence: float | None = Field(None, ge=0, le=1)
    status: str | None = None  # central admin: confirme | estime | propose
    assistant_draft: bool = False


class EventPatch(BaseModel):
    """PATCH /events/{id}: only the fields sent are changed. Visibility can't be changed (it drives validation)."""
    title: str | None = Field(None, min_length=3, max_length=200)
    category: str | None = None
    start: str | None = None
    end: str | None = None
    scope: str | None = Field(None, max_length=120)
    channels: list[str] | None = Field(None, min_length=1)
    impact: str | None = None
    description: str | None = Field(None, max_length=2000)
    source_comment: str | None = Field(None, max_length=1000)
    confidence: float | None = Field(None, ge=0, le=1)
    status: str | None = None  # central admin, calendar events only


class EventOut(BaseModel):
    event_id: str
    source: str  # calendar | declared
    bank_id: str | None
    title: str
    category: str
    start: str
    end: str
    scope: str
    channels: list[str]
    impact: str
    description: str
    source_comment: str
    status: str
    visibility: str
    confidence: float | None
    created_by: str
    responsible_user: str
    validated_by: str | None
    validated_at: str | None
    created_at: str
    updated_at: str
    can_edit: bool
    can_validate: bool
    rule_applied: str | None = None  # only in the POST response


class ApproveIn(BaseModel):
    comment: str | None = Field(None, max_length=1000)


class RejectIn(BaseModel):
    comment: str = Field(min_length=1, max_length=1000)  # a rejection always needs a reason (CLAUDE.md §7.6)


# ---------- audit (§7.5) ----------
class AuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    audit_id: str
    entity_type: str
    entity_id: str
    action: str
    actor_user_id: str
    action_timestamp: str
    field_changed: str | None
    old_value: str | None
    new_value: str | None
    comment: str | None


# ---------- alerts (§7.4) ----------
class AlertOut(BaseModel):
    alert_id: str
    run_id: str
    bank_id: str
    channel: str | None  # None = bank total
    start: str
    end: str
    horizon: str  # 1h | 24h | 168h
    priority: str  # haute | moyenne | basse
    title: str  # always "Pic de volume attendu"
    reason: str
    suggested_action: str
    pct_vs_normal: float
    capacity_pct: float | None  # only when compared with capacity_tx_per_hour
    linked_event_ids: list[str]
    status: str  # nouvelle | prise_en_compte | remplacee
    ack_by: str | None
    ack_at: str | None
    ack_comment: str | None


class AckIn(BaseModel):
    comment: str = Field(min_length=1, max_length=1000)


class AlertRuleIO(BaseModel):
    """One threshold rule. bank_id/channel None = applies to all. The most specific rule wins."""
    model_config = ConfigDict(from_attributes=True)

    id: int | None = None  # None = new rule (PUT)
    bank_id: str | None = None
    channel: str | None = None
    pct_increase: float = Field(30.0, gt=0, le=1000)
    min_volume: float = Field(100.0, ge=0)
    abs_threshold: float | None = Field(None, gt=0)
    capacity_pct: float = Field(85.0, gt=0, le=200)


RunOut.model_rebuild()


# ---------- admin (§7.5) ----------
class AdminUserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: str
    role: str
    bank_id: str | None
    full_name: str
    email: str
    active: bool


class AdminUserIn(BaseModel):
    user_id: str = Field(pattern=r"^USR_[A-Z0-9_]{2,16}$", examples=["USR_B01_U03"])
    role: str  # central_admin | bank_admin | bank_user
    bank_id: str | None = None  # required for bank roles, empty for central_admin
    full_name: str = Field(min_length=3, max_length=120)
    email: str = Field(min_length=3, max_length=120)  # synthetic demo addresses only
    password: str | None = Field(None, min_length=8, max_length=128)  # default: DEMO_PASSWORD from .env


class AdminUserPatch(BaseModel):
    role: str | None = None
    bank_id: str | None = None
    full_name: str | None = Field(None, min_length=3, max_length=120)
    email: str | None = Field(None, min_length=3, max_length=120)
    active: bool | None = None  # no delete: deactivate instead
    password: str | None = Field(None, min_length=8, max_length=128)


class CategoryIO(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str | None = Field(None, pattern=r"^[a-z0-9_]{2,60}$")  # default: built from label_fr
    label_fr: str = Field(min_length=2, max_length=120)
    effect_group: str
    source: str  # calendar | declared


class ValidationRuleIO(BaseModel):
    """One row per (role, visibility). Only max_impact_auto and validator_role can be changed."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    role: str
    visibility: str
    max_impact_auto: str | None  # faible | moyen | eleve | None (= never automatic)
    validator_role: str  # central_admin | bank_admin


# ---------- Smart Window Advisor (GET /forecasts/windows) ----------
class AdviceWindow(BaseModel):
    start: str  # first hour of the slot, +01:00
    end: str  # last hour of the slot (inclusive)
    volume: float  # forecast transactions on the concerned channels over the slot (exposed to the event)
    peak_channels: float  # highest forecast hour on the concerned channels
    projected_peak: float  # prudent bank peak with the event's measured effect (P90 based), tx/h
    capacity_pct: float | None  # projected_peak as % of the nominal capacity (ratio only, CLAUDE.md §7.1)
    peak_hours: int  # hours of the slot already flagged "Pic de volume attendu" on these channels
    rank: int | None = None
    is_requested: bool = False
    change_pct: float | None = None  # vs the slot the user chose: volume (reduction) or projected peak (addition)
    capacity_points: float | None = None  # capacity_pct difference vs the chosen slot


class WindowAdviceOut(BaseModel):
    run_id: str
    model: str
    bank_id: str
    category: str
    channels: list[str]
    duration_hours: int
    mode: Literal["reduction", "addition"]  # the event lowers (maintenance) or raises (campaign) volume
    factor: float  # measured effect of the category (ml/artifacts/uplift.json), x volume
    factor_lo: float | None
    factor_hi: float | None
    capacity_tx_per_hour: int | None
    horizon_start: str | None
    horizon_end: str | None
    requested: AdviceWindow | None  # the slot chosen in the form, when it is inside the 7-day horizon
    windows: list[AdviceWindow]  # top 3 non-overlapping slots, best first
    note: str = "Suggestion : estimation, pas une certitude. La décision reste à l'utilisateur."


# ---------- Pics inexpliqués (GET /deviations, POST /deviations/{id}/dismiss) ----------
class DeviationEvent(BaseModel):
    event_id: str
    title: str
    status: str


class DeviationReviewOut(BaseModel):
    actor_user_id: str
    reviewed_at: str
    comment: str


class DeviationOut(BaseModel):
    deviation_id: str  # DEV_BNK_01_GAB_2026102606_H
    bank_id: str
    channel: str
    direction: Literal["hausse", "baisse"]
    start: str  # first flagged hour, +01:00
    end: str  # last flagged hour (inclusive)
    hours: int  # flagged hours in the period
    peak_ts: str  # hour with the largest gap
    observed: float  # at peak_ts
    yhat: float
    lo: float
    hi: float
    ratio: float | None  # observed / forecast at peak_ts
    gap_volume: float  # sum of (observed - forecast) over the flagged hours
    status: Literal["a_traiter", "explique", "ignore"]
    linked_event_ids: list[str]  # events the bank may see that overlap the period on this channel
    linked_events: list[DeviationEvent]
    review: DeviationReviewOut | None


class DeviationsOut(BaseModel):
    window_start: str  # forecast origin (demo clock - 7 days)
    window_end: str  # demo clock
    model: str
    spike_factor: float
    drop_factor: float
    min_volume: float
    counts: dict[str, dict[str, int]]  # {bank_id: {a_traiter, explique, ignore}}
    items: list[DeviationOut]
    note: str = "Écart constaté après coup entre la réalité et la prévision. Aucune cause n'est supposée : la banque déclare la cause ou ignore l'écart."


class DismissIn(BaseModel):
    comment: str = Field(min_length=3, max_length=1000)
