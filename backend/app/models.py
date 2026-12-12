"""All database tables (ARCHITECTURE.md §6).

Conventions:
- timestamps are ISO 8601 TEXT with '+01:00' (always written through timeutil.to_iso) -> string comparison = time order
- statuses / roles / impacts are ASCII codes (backend/app/codes.py)
- lists (channels, linked ids, bank ids) are comma-separated TEXT
"""
from sqlalchemy import Boolean, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db import Base


class Bank(Base):
    __tablename__ = "banks"
    bank_id: Mapped[str] = mapped_column(String(10), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    bank_type: Mapped[str] = mapped_column(String(40))
    market_share: Mapped[float] = mapped_column(Float)
    annual_growth_rate: Mapped[float] = mapped_column(Float)
    capacity_tx_per_hour: Mapped[int] = mapped_column(Integer)
    primary_regions: Mapped[str] = mapped_column(String(80))
    weight_centre: Mapped[float] = mapped_column(Float)
    weight_ouest: Mapped[float] = mapped_column(Float)
    weight_est: Mapped[float] = mapped_column(Float)
    weight_sud: Mapped[float] = mapped_column(Float)
    launch_tpe: Mapped[str] = mapped_column(String(25))
    launch_gab: Mapped[str] = mapped_column(String(25))
    launch_ecommerce: Mapped[str] = mapped_column(String(25))
    launch_mobile: Mapped[str] = mapped_column(String(25))
    launch_guichet: Mapped[str] = mapped_column(String(25))

    def launch(self, channel: str) -> str:
        return getattr(self, f"launch_{channel.lower()}")


class User(Base):
    __tablename__ = "users"
    user_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    role: Mapped[str] = mapped_column(String(20))  # central_admin | bank_admin | bank_user
    bank_id: Mapped[str | None] = mapped_column(ForeignKey("banks.bank_id"))  # NULL for central_admin
    full_name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(100))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[str] = mapped_column(String(25))


class TransactionHourly(Base):
    __tablename__ = "transactions_hourly"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[str] = mapped_column(String(25))
    bank_id: Mapped[str] = mapped_column(ForeignKey("banks.bank_id"))
    channel: Mapped[str] = mapped_column(String(10))
    tx_count: Mapped[float | None] = mapped_column(Float)  # NULL = feed gap (missing data), NOT zero
    approved_count: Mapped[float | None] = mapped_column(Float)
    declined_count: Mapped[float | None] = mapped_column(Float)
    amount_dzd: Mapped[float | None] = mapped_column(Float)
    __table_args__ = (
        UniqueConstraint("ts", "bank_id", "channel", name="uq_tx_ts_bank_channel"),
        Index("ix_tx_bank_channel_ts", "bank_id", "channel", "ts"),
    )


class EventCategory(Base):
    __tablename__ = "event_categories"
    code: Mapped[str] = mapped_column(String(60), primary_key=True)
    label_fr: Mapped[str] = mapped_column(String(120))
    effect_group: Mapped[str] = mapped_column(String(40))
    source: Mapped[str] = mapped_column(String(10))  # calendar | declared


class Event(Base):
    """Calendar events (CAL_xxxx, bank_id NULL) and bank-declared events (DEC_xxxx) in ONE table."""
    __tablename__ = "events"
    event_id: Mapped[str] = mapped_column(String(12), primary_key=True)
    source: Mapped[str] = mapped_column(String(10))  # calendar | declared
    bank_id: Mapped[str | None] = mapped_column(ForeignKey("banks.bank_id"))
    title: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(ForeignKey("event_categories.code"))
    start: Mapped[str] = mapped_column(String(25))
    end: Mapped[str] = mapped_column(String(25))
    scope: Mapped[str] = mapped_column(String(120))
    channels: Mapped[str] = mapped_column(String(80))  # "TPE,GAB"
    impact: Mapped[str] = mapped_column(String(10))  # faible | moyen | eleve
    description: Mapped[str] = mapped_column(Text, default="")
    source_comment: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(12))  # confirme|estime|propose|en_attente|approuve|rejete
    visibility: Mapped[str] = mapped_column(String(25))  # public|publie_immediatement|soumis_validation|organisation_uniquement
    confidence: Mapped[float | None] = mapped_column(Float)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.user_id"))
    responsible_user: Mapped[str] = mapped_column(ForeignKey("users.user_id"))
    validated_by: Mapped[str | None] = mapped_column(ForeignKey("users.user_id"))
    validated_at: Mapped[str | None] = mapped_column(String(25))
    created_at: Mapped[str] = mapped_column(String(25))
    updated_at: Mapped[str] = mapped_column(String(25))
    __table_args__ = (Index("ix_events_start_end", "start", "end"), Index("ix_events_bank", "bank_id"))

    @property
    def channel_list(self) -> list[str]:
        return [c for c in self.channels.split(",") if c]


class AuditLog(Base):
    """APPEND-ONLY. Write only through services/audit.py. No update/delete anywhere in the code."""
    __tablename__ = "audit_log"
    audit_id: Mapped[str] = mapped_column(String(12), primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(20))
    entity_id: Mapped[str] = mapped_column(String(20), index=True)
    action: Mapped[str] = mapped_column(String(20))
    actor_user_id: Mapped[str] = mapped_column(String(20))
    action_timestamp: Mapped[str] = mapped_column(String(25), index=True)
    field_changed: Mapped[str | None] = mapped_column(String(40))
    old_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)
    comment: Mapped[str | None] = mapped_column(Text)


class ValidationRule(Base):
    """What happens when `role` declares an event with `visibility`:
    impact <= max_impact_auto -> 'approuve' at once; otherwise 'en_attente' for `validator_role`.
    max_impact_auto NULL = never automatic. publie_immediatement above the limit is forced to soumis_validation."""
    __tablename__ = "validation_rules"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    role: Mapped[str] = mapped_column(String(20))
    visibility: Mapped[str] = mapped_column(String(25))
    max_impact_auto: Mapped[str | None] = mapped_column(String(10))
    validator_role: Mapped[str] = mapped_column(String(20))


class AlertRule(Base):
    """bank_id/channel NULL = default rule. A more specific rule overrides the default."""
    __tablename__ = "alert_rules"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bank_id: Mapped[str | None] = mapped_column(ForeignKey("banks.bank_id"))
    channel: Mapped[str | None] = mapped_column(String(10))
    pct_increase: Mapped[float] = mapped_column(Float, default=30.0)
    min_volume: Mapped[float] = mapped_column(Float, default=100.0)
    abs_threshold: Mapped[float | None] = mapped_column(Float)
    capacity_pct: Mapped[float] = mapped_column(Float, default=85.0)


class ForecastRun(Base):
    __tablename__ = "forecast_runs"
    run_id: Mapped[str] = mapped_column(String(12), primary_key=True)
    as_of: Mapped[str] = mapped_column(String(25))
    created_at: Mapped[str] = mapped_column(String(25))
    created_by: Mapped[str] = mapped_column(ForeignKey("users.user_id"))
    bank_ids: Mapped[str] = mapped_column(String(80))
    model_version: Mapped[str] = mapped_column(String(40))
    scenario: Mapped[bool] = mapped_column(Boolean, default=False)


class ForecastPoint(Base):
    __tablename__ = "forecast_points"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("forecast_runs.run_id"), index=True)
    bank_id: Mapped[str] = mapped_column(String(10))
    channel: Mapped[str] = mapped_column(String(10))
    ts: Mapped[str] = mapped_column(String(25))
    lead: Mapped[int] = mapped_column(Integer)
    yhat: Mapped[float] = mapped_column(Float)
    lo: Mapped[float] = mapped_column(Float)
    hi: Mapped[float] = mapped_column(Float)
    baseline: Mapped[float | None] = mapped_column(Float)
    normal: Mapped[float | None] = mapped_column(Float)
    is_peak: Mapped[bool] = mapped_column(Boolean, default=False)
    scenario_yhat: Mapped[float | None] = mapped_column(Float)


class ForecastExplanation(Base):
    """BE-11: estimated effect of one event on one bank's run = forecast with vs without it (ml.predict.explain).
    Stored with the run so the numbers on screen always match the run they came from."""
    __tablename__ = "forecast_explanations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("forecast_runs.run_id"), index=True)
    bank_id: Mapped[str] = mapped_column(String(10))
    event_id: Mapped[str] = mapped_column(String(12))
    title: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(15))
    effect_pct: Mapped[float] = mapped_column(Float)
    effect_lo_pct: Mapped[float | None] = mapped_column(Float)
    effect_hi_pct: Mapped[float | None] = mapped_column(Float)
    start: Mapped[str] = mapped_column(String(25))
    end: Mapped[str] = mapped_column(String(25))


class Alert(Base):
    __tablename__ = "alerts"
    alert_id: Mapped[str] = mapped_column(String(12), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("forecast_runs.run_id"))
    bank_id: Mapped[str] = mapped_column(ForeignKey("banks.bank_id"), index=True)
    channel: Mapped[str | None] = mapped_column(String(10))  # NULL = bank total
    start: Mapped[str] = mapped_column(String(25))
    end: Mapped[str] = mapped_column(String(25))
    horizon: Mapped[str] = mapped_column(String(5))  # 1h | 24h | 168h
    priority: Mapped[str] = mapped_column(String(10))  # haute | moyenne | basse
    title: Mapped[str] = mapped_column(String(60), default="Pic de volume attendu")
    reason: Mapped[str] = mapped_column(Text)
    suggested_action: Mapped[str] = mapped_column(Text)
    pct_vs_normal: Mapped[float] = mapped_column(Float)
    capacity_pct: Mapped[float | None] = mapped_column(Float)
    linked_event_ids: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(20), default="nouvelle")  # nouvelle | prise_en_compte | remplacee
    ack_by: Mapped[str | None] = mapped_column(ForeignKey("users.user_id"))
    ack_at: Mapped[str | None] = mapped_column(String(25))
    ack_comment: Mapped[str | None] = mapped_column(Text)


class DeviationReview(Base):
    """A person's decision on an unexplained deviation ("Pics inexpliqués"): only "ignore" is stored here;
    declaring the cause goes through the normal POST /events. One row per deviation, never updated or deleted.
    The deviations themselves are computed on the fly (services/deviations.py), not stored."""
    __tablename__ = "deviation_reviews"
    deviation_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    bank_id: Mapped[str] = mapped_column(ForeignKey("banks.bank_id"), index=True)
    action: Mapped[str] = mapped_column(String(10), default="ignore")
    comment: Mapped[str] = mapped_column(Text)
    actor_user_id: Mapped[str] = mapped_column(ForeignKey("users.user_id"))
    reviewed_at: Mapped[str] = mapped_column(String(25))
