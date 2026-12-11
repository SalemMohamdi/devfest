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
