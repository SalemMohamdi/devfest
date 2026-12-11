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
