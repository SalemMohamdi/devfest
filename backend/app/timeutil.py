"""Time helpers. The whole platform uses Africa/Algiers = FIXED UTC+01:00 (no daylight saving).

Rules (CLAUDE.md §7.4):
- the API always returns "YYYY-MM-DDTHH:MM:SS+01:00"
- never use naive datetimes or the server's local time for logic
"""
from datetime import datetime, timedelta, timezone

ALGIERS = timezone(timedelta(hours=1), name="Africa/Algiers")


def parse_iso(value: str | datetime) -> datetime:
    """Parse an ISO 8601 string (or datetime) into an aware datetime in +01:00.
    A naive value is assumed to already be Algiers time."""
    dt = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ALGIERS)
    return dt.astimezone(ALGIERS)


def to_iso(value: datetime | str | None) -> str | None:
    """Format as 'YYYY-MM-DDTHH:MM:SS+01:00' (seconds precision)."""
    if value is None:
        return None
    return parse_iso(value).replace(microsecond=0).isoformat()


def now() -> datetime:
    """Real current time in Algiers (for audit timestamps, created_at...). NOT the demo clock."""
    return datetime.now(ALGIERS).replace(microsecond=0)
