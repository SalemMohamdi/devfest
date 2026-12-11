"""RLS-transaction queries shared by the dashboard and Gemini assistant."""

from app.db import read_frame


def scope_bank(account, requested=None):
    if account.bank_id is not None and requested not in (None, account.bank_id):
        raise PermissionError("The requested bank is outside the active account scope.")
    return account.bank_id or requested


def run_kinds(replay):
    return ["replay"] if replay else ["november", "scenario"]


def latest_forecasts(conn, start, end, horizons, bank=None, channel=None, *, replay=False):
    return read_frame(conn, """
        SELECT DISTINCT ON (bank_id, channel, timestamp_hour, horizon_hours) *
        FROM forecasts_hourly
        WHERE timestamp_hour BETWEEN %s AND %s AND horizon_hours = ANY(%s::smallint[])
          AND run_kind = ANY(%s::text[]) AND (%s::text IS NULL OR bank_id = %s)
          AND (%s::text IS NULL OR channel = %s)
        ORDER BY bank_id, channel, timestamp_hour, horizon_hours, generated_at DESC, forecast_run_id DESC
        """, (start, end, list(horizons), run_kinds(replay), bank, bank, channel, channel))


def observations(conn, start, end, bank=None, channel=None):
    return read_frame(conn, """
        SELECT bank_id, channel, timestamp_hour, tx_count, is_active, is_missing_telemetry
        FROM transactions_hourly_clean
        WHERE timestamp_hour BETWEEN %s AND %s AND (%s::text IS NULL OR bank_id = %s)
          AND (%s::text IS NULL OR channel = %s)
        ORDER BY timestamp_hour, bank_id, channel
        """, (start, end, bank, bank, channel, channel))


def latest_alerts(conn, start, end, horizons, bank=None, channel=None, *, replay=False, history=False):
    params = (start, end, list(horizons), run_kinds(replay), bank, bank)
    scope = """timestamp_hour BETWEEN %s AND %s AND horizon_hours = ANY(%s::smallint[])
              AND run_kind = ANY(%s::text[]) AND (%s::text IS NULL OR bank_id = %s)"""
    if history:
        return read_frame(conn, f"""
            SELECT * FROM alerts_log WHERE {scope} AND (%s::text IS NULL OR channel = %s)
            ORDER BY timestamp_hour, horizon_hours, bank_id, alert_id
            """, params + (channel, channel))
    return read_frame(conn, f"""
        WITH latest AS (
            SELECT DISTINCT ON (bank_id, timestamp_hour, horizon_hours)
                bank_id, timestamp_hour, horizon_hours, forecast_run_id
            FROM forecasts_hourly WHERE {scope}
            ORDER BY bank_id, timestamp_hour, horizon_hours, generated_at DESC, forecast_run_id DESC
        )
        SELECT a.* FROM latest JOIN alerts_log a USING (bank_id, timestamp_hour, horizon_hours, forecast_run_id)
        WHERE (%s::text IS NULL OR a.channel = %s)
        ORDER BY a.timestamp_hour, a.horizon_hours, a.bank_id, a.alert_id
        """, params + (channel, channel))


def qualified_metrics(conn, bank=None):
    return read_frame(conn, """
        SELECT * FROM cv_metrics WHERE bank_id IS NOT DISTINCT FROM %s::text
        ORDER BY fold, model, horizon_hours, channel NULLS FIRST, slice
        """, (bank,))


def event_calendar(conn):
    return read_frame(conn, """
        SELECT event_id AS event_id, null::text AS bank_id, title, category AS category, start_datetime,
               end_datetime, channels_concerned, validation_status, confidence_level, 'central' AS visibility
        FROM raw_calendar_events
        UNION ALL
        SELECT declared_event_id, bank_id, title, event_type, start_datetime, end_datetime, channels_concerned,
               validation_status, null::real, visibility FROM raw_declared_events
        ORDER BY start_datetime, event_id
        """)
