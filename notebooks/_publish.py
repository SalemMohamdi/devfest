"""Promote verified reference and forecast output to the main branch."""

from psycopg import sql

from app.db import ROOT, copy_frame, database_config, owner_transaction, read_frame, settings
from app.features import HORIZONS
from notebooks.local_branch import snapshot

TABLES = (
    "raw_banks", "raw_users", "raw_calendar_events", "raw_declared_events", "raw_event_audit_log",
    "raw_peak_labels", "raw_transactions_hourly", "transactions_hourly_clean", "cv_metrics",
    "calibration_offsets", "alert_rules", "forecasts_hourly", "alerts_log",
)
UPDATED_FIELDS = {
    "cv_metrics": ("n", "wape", "mase", "wql", "picp", "peak_recall", "peak_precision", "peak_pr_auc", "false_alarm_rate"),
    "calibration_offsets": ("n", "interval_offset", "upper_tail_offset"),
}
NATURAL_KEYS = {
    "cv_metrics": ("model", "fold", "horizon_hours", "bank_id", "channel", "slice"),
    "calibration_offsets": ("horizon_hours", "bank_id", "channel"),
}
ALERT_MIGRATIONS = ("05_observed_anomaly_priority.sql", "06_observed_capacity.sql")


def publish_replay(run_id=None):
    """Promote a verified October run into an initialized dashboard database."""
    with owner_transaction("prod-nov2026") as source, owner_transaction("main") as main:
        if run_id is None:
            latest = source.execute("""
                SELECT forecast_run_id FROM forecasts_hourly WHERE run_kind = 'replay'
                GROUP BY forecast_run_id ORDER BY max(generated_at) DESC, forecast_run_id DESC LIMIT 1
            """).fetchone()
            if latest is None:
                raise ValueError("Run Stage 5 to generate the October replay.")
            run_id = latest[0]
        for filename in ALERT_MIGRATIONS:
            main.execute((ROOT / "sql" / filename).read_text(encoding="utf-8"))
        for name in ("forecasts_hourly", "alerts_log"):
            table = sql.Identifier(name)
            query = sql.SQL("FROM {} WHERE run_kind = 'replay' AND forecast_run_id = %s").format(table)
            frame = read_frame(source, sql.SQL("SELECT * ") + query, (run_id,))
            if name == "forecasts_hourly" and len(frame) != 18000 * len(HORIZONS):
                raise ValueError("The October replay forecast is incomplete.")
            copy_frame(main, name, frame, conflict="ON CONFLICT DO NOTHING")
            if main.execute(sql.SQL("SELECT count(*) ") + query, (run_id,)).fetchone()[0] != len(frame):
                raise ValueError(f"The promoted {name} count differs from Stage 5.")
    return run_id


def publish_main():
    if not settings().get("NEON_DIRECT_URL") and snapshot("prod-nov2026", "main"):
        return
    _, _, password, _ = database_config("main")
    with owner_transaction("prod-nov2026") as source, owner_transaction("main") as main:
        for filename in ("01_schema.sql", "02_rls_policies.sql", *ALERT_MIGRATIONS):
            main.execute((ROOT / "sql" / filename).read_text(encoding="utf-8"))
        main.execute(sql.SQL("ALTER ROLE app_user PASSWORD {}").format(sql.Literal(password)))
        main.execute("ALTER TABLE raw_declared_events DISABLE TRIGGER declaration_guard")
        main.execute("ALTER TABLE raw_declared_events DISABLE TRIGGER declaration_audit")
        for table in TABLES:
            relation = sql.Identifier("public", table)
            empty = source.execute(sql.SQL("SELECT * FROM {} LIMIT 0").format(relation))
            names = [column.name for column in empty.description if not (table == "cv_metrics" and column.name == "metric_id")]
            columns = sql.SQL(", ").join(map(sql.Identifier, names))
            main.execute(sql.SQL("CREATE TEMP TABLE stage_promotion ON COMMIT DROP AS SELECT {} FROM {} WITH NO DATA")
                         .format(columns, relation))
            query = sql.SQL("COPY (SELECT {} FROM {}) TO STDOUT (FORMAT CSV)").format(columns, relation)
            with source.cursor().copy(query) as initial, main.cursor().copy(
                "COPY stage_promotion FROM STDIN (FORMAT CSV)"
            ) as destination:
                batch = bytearray()
                for data in initial:
                    batch.extend(data)
                    if len(batch) >= 131072:
                        destination.write(batch)
                        batch.clear()
                if batch:
                    destination.write(batch)
            conflict = sql.SQL("ON CONFLICT DO NOTHING")
            if table in UPDATED_FIELDS:
                key = sql.SQL(", ").join(map(sql.Identifier, NATURAL_KEYS[table]))
                updates = sql.SQL(", ").join(sql.SQL("{} = EXCLUDED.{}").format(sql.Identifier(c), sql.Identifier(c))
                                             for c in UPDATED_FIELDS[table])
                conflict = sql.SQL("ON CONFLICT ({}) DO UPDATE SET {}").format(key, updates)
            main.execute(sql.SQL("INSERT INTO {} ({}) SELECT {} FROM stage_promotion {}")
                         .format(relation, columns, columns, conflict))
            main.execute("DROP TABLE stage_promotion")
        main.execute("ALTER TABLE raw_declared_events ENABLE TRIGGER declaration_guard")
        main.execute("ALTER TABLE raw_declared_events ENABLE TRIGGER declaration_audit")
        for table, column in (("cv_metrics", "metric_id"), ("alert_rules", "rule_id")):
            main.execute(
                sql.SQL("SELECT setval(pg_get_serial_sequence(%s,%s), greatest(1,max({}))) FROM {}")
                .format(sql.Identifier(column), sql.Identifier(table)),
                (table, column),
            )
