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
