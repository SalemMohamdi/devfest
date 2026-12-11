"""Pydantic request/response shapes (ARCHITECTURE.md §7). JSON keys are snake_case."""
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
    alerts: list[dict]  # filled by the alert engine (BE-8)


# ---------- events (§7.3) ----------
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
