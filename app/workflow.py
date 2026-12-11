"""Human-authorized event mutations, alert rules and acknowledgement."""

from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from psycopg.rows import dict_row

from app.db import ZONE
from app.events import DECLARED, VISIBILITIES

Channel = Literal["TPE", "GAB", "ECOMMERCE", "MOBILE", "GUICHET"]
Impact = Literal["faible", "moyen", "élevé"]
Visibility = Literal["soumis_validation", "publié_immédiatement", "organisation_uniquement"]


class EventDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    bank_id: str = Field(pattern=r"^BNK_0[1-5]$")
    title: str = Field(min_length=1, max_length=160)
    event_type: str
    start_datetime: datetime
    end_datetime: datetime
    channels: list[Channel] = Field(min_length=1, max_length=5)
    declared_impact: Impact
    description: str = Field(default="", max_length=600)
    visibility: Visibility = "soumis_validation"

    @field_validator("event_type")
    @classmethod
    def known_event_type(cls, value):
        if value not in DECLARED:
            raise ValueError("Use one of the seven declaration types.")
        return value

    @field_validator("start_datetime", "end_datetime")
    @classmethod
    def algerian_time(cls, value):
        if value.tzinfo is None:
            raise ValueError("Submit an ISO 8601 timestamp with the Africa/Algiers offset.")
        return value.astimezone(ZoneInfo(ZONE))

    @model_validator(mode="after")
    def valid_window(self):
        if self.end_datetime < self.start_datetime or len(self.channels) != len(set(self.channels)):
            raise ValueError("End must be at or after start, with distinct channels.")
        return self


def advisory_scenario_lock(conn):
    conn.execute("SELECT pg_advisory_xact_lock(859538179)")


def event_row(conn, event_id, *, lock=False):
    with conn.cursor(row_factory=dict_row) as cursor:
        command = "SELECT * FROM raw_declared_events WHERE declared_event_id = %s"
        cursor.execute(command + " FOR UPDATE" if lock else command, (event_id,))
        return cursor.fetchone()


def declare(conn, account, draft, service=None):
    if account.bank_id and account.bank_id != draft.bank_id:
        raise PermissionError("Declare within the active bank.")
    advisory_scenario_lock(conn)
    with conn.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            """INSERT INTO raw_declared_events
               (bank_id, title, event_type, start_datetime, end_datetime, channels_concerned, declared_impact, description, visibility)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
            (draft.bank_id, draft.title, draft.event_type, draft.start_datetime, draft.end_datetime,
             ",".join(draft.channels), draft.declared_impact, draft.description, draft.visibility),
        )
        event = cursor.fetchone()
    return event, refresh_if_publication(conn, account, service, event)


def refresh_if_publication(conn, account, service, event, previous=None):
    if service is not None and event["validation_status"] == "approuvé":
        return service.refresh_event(conn, account, event, previous)
    return None


def decide(conn, account, event_id, status, service=None):
    if not account.can_review or status not in ("approuvé", "rejeté"):
        raise PermissionError("A reviewing account must make the validation decision.")
    advisory_scenario_lock(conn)
    with conn.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            """UPDATE raw_declared_events SET validation_status = %s
               WHERE declared_event_id = %s AND validation_status = 'en_attente' RETURNING *""",
            (status, event_id),
        )
        event = cursor.fetchone()
    if event is None:
        raise ValueError("The pending declaration is unavailable to this reviewer.")
    return event, refresh_if_publication(conn, account, service, event)


def amend(conn, account, event_id, start, end, impact, service=None):
    if end < start or impact not in ("faible", "moyen", "élevé"):
        raise ValueError("Check the event window and impact.")
    advisory_scenario_lock(conn)
    previous = event_row(conn, event_id, lock=True)
    with conn.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            """UPDATE raw_declared_events SET start_datetime=%s, end_datetime=%s, declared_impact=%s
               WHERE declared_event_id=%s RETURNING *""",
            (start, end, impact, event_id),
        )
        event = cursor.fetchone()
    if event is None:
        raise PermissionError("This account cannot amend the declaration.")
    return event, refresh_if_publication(conn, account, service, event, previous)


def save_rule(conn, account, bank, channel, threshold, surge, warning, critical, enabled):
    if not account.can_review or account.bank_id not in (None, bank):
        raise PermissionError("Only an administrator for this bank can change alert rules.")
    if warning is not None and critical is not None and critical < warning:
        raise ValueError("Critical capacity percentage must be at least the warning percentage.")
    return conn.execute(
        """UPDATE alert_rules SET absolute_tx_per_hour=%s, relative_surge_pct=%s, capacity_warning_pct=%s,
                capacity_critical_pct=%s, enabled=%s
           WHERE bank_id=%s AND channel IS NOT DISTINCT FROM %s""",
        (threshold or None, surge or None, warning, critical, enabled, bank, channel),
    ).rowcount


def acknowledge(conn, account, alert_id):
    return conn.execute(
        """UPDATE alerts_log SET acknowledged_by=%s, acknowledged_at=clock_timestamp()
           WHERE alert_id=%s AND acknowledged_at IS NULL""", (account.user_id, alert_id)
    ).rowcount
