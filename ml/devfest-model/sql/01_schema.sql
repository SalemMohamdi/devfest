SET TIME ZONE 'Africa/Algiers';
REVOKE CREATE ON SCHEMA public FROM PUBLIC;

DO $$
BEGIN
    CREATE DOMAIN payment_channel AS text CHECK (VALUE IN ('TPE', 'GAB', 'ECOMMERCE', 'MOBILE', 'GUICHET'));
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

CREATE TABLE IF NOT EXISTS raw_banks (
    bank_id text PRIMARY KEY,
    bank_name text NOT NULL,
    bank_type text NOT NULL,
    market_share real NOT NULL,
    annual_growth_rate real NOT NULL,
    capacity_tx_per_hour integer NOT NULL CHECK (capacity_tx_per_hour > 0),
    primary_regions text NOT NULL,
    "weight_Centre" real NOT NULL, "weight_Ouest" real NOT NULL,
    "weight_Est" real NOT NULL, "weight_Sud" real NOT NULL,
    "share_TPE" real NOT NULL, "share_GAB" real NOT NULL, "share_ECOMMERCE" real NOT NULL,
    "share_MOBILE" real NOT NULL, "share_GUICHET" real NOT NULL,
    "launch_TPE" timestamptz NOT NULL, "launch_GAB" timestamptz NOT NULL,
    "launch_ECOMMERCE" timestamptz NOT NULL, "launch_MOBILE" timestamptz NOT NULL,
    "launch_GUICHET" timestamptz NOT NULL
);

CREATE TABLE IF NOT EXISTS raw_users (
    user_id text PRIMARY KEY,
    role text NOT NULL CHECK (role IN ('administrateur_central','administrateur_banque','utilisateur_banque')),
    bank_id text REFERENCES raw_banks,
    full_name text NOT NULL,
    email text NOT NULL,
    created_at timestamptz NOT NULL,
    CHECK ((role = 'administrateur_central') = (bank_id IS NULL))
);

CREATE TABLE IF NOT EXISTS raw_transactions_hourly (
    source_row bigint PRIMARY KEY,
    timestamp_hour timestamptz NOT NULL,
    bank_id text NOT NULL REFERENCES raw_banks,
    channel payment_channel NOT NULL,
    tx_count integer CHECK (tx_count >= 0),
    approved_count integer CHECK (approved_count >= 0),
    declined_count integer CHECK (declined_count >= 0),
    amount_dzd numeric(16,2) CHECK (amount_dzd >= 0),
    CHECK (tx_count = approved_count + declined_count),
    CHECK (date_trunc('hour', timestamp_hour, 'Africa/Algiers') = timestamp_hour)
);
CREATE INDEX IF NOT EXISTS raw_tx_scope_time ON raw_transactions_hourly (bank_id, channel, timestamp_hour);

CREATE TABLE IF NOT EXISTS raw_calendar_events (
    event_id text PRIMARY KEY,
    title text NOT NULL,
    category text NOT NULL CHECK (category IN ('jour férié national', 'fête religieuse', 'Ramadan',
        'rentrée scolaire', 'salaires/pensions/prestations', 'sport', 'soldes et campagnes commerciales',
        'activité touristique', 'échéance administrative ou financière')),
    start_datetime timestamptz NOT NULL,
    end_datetime timestamptz NOT NULL,
    scope text NOT NULL,
    channels_concerned text NOT NULL,
    expected_impact text NOT NULL CHECK (expected_impact IN ('faible','moyen','élevé')),
    description text,
    source text,
    validation_status text NOT NULL CHECK (validation_status IN ('confirmé','estimé','proposé')),
    confidence_level real NOT NULL CHECK (confidence_level BETWEEN 0 AND 1),
    responsible_user text NOT NULL REFERENCES raw_users,
    CHECK (end_datetime >= start_datetime),
    CHECK (string_to_array(channels_concerned, ',') <@ ARRAY['TPE','GAB','ECOMMERCE','MOBILE','GUICHET']
        AND channels_concerned <> '')
);
CREATE INDEX IF NOT EXISTS calendar_window ON raw_calendar_events USING gist (tstzrange(start_datetime, end_datetime, '[]'));

CREATE TABLE IF NOT EXISTS raw_declared_events (
    declared_event_id text PRIMARY KEY DEFAULT ('LIVE_' || gen_random_uuid()::text),
    bank_id text NOT NULL REFERENCES raw_banks,
    created_by text NOT NULL REFERENCES raw_users,
    title text NOT NULL CHECK (length(trim(title)) BETWEEN 1 AND 160),
    event_type text NOT NULL CHECK (event_type IN ('promotion commerçant', 'campagne de souscription',
        'campagne de factures', 'tranche AADL', 'mise en service d''un service numérique',
        'maintenance ou incident planifié', 'billetterie en ligne')),
    start_datetime timestamptz NOT NULL,
    end_datetime timestamptz NOT NULL,
    channels_concerned text NOT NULL,
    declared_impact text NOT NULL CHECK (declared_impact IN ('faible','moyen','élevé')),
    description text,
    declared_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    visibility text NOT NULL CHECK (visibility IN ('soumis_validation','publié_immédiatement','organisation_uniquement')),
    validation_status text NOT NULL CHECK (validation_status IN ('approuvé','rejeté','en_attente')),
    validated_by text REFERENCES raw_users,
    validated_at timestamptz,
    CHECK (end_datetime >= start_datetime),
    CHECK (string_to_array(channels_concerned, ',') <@ ARRAY['TPE','GAB','ECOMMERCE','MOBILE','GUICHET']
        AND channels_concerned <> '')
);
CREATE INDEX IF NOT EXISTS declared_window ON raw_declared_events USING gist (tstzrange(start_datetime, end_datetime, '[]'));
CREATE INDEX IF NOT EXISTS declared_decisions ON raw_declared_events (bank_id, validation_status, start_datetime);

CREATE TABLE IF NOT EXISTS raw_event_audit_log (
    audit_id text PRIMARY KEY DEFAULT ('AUD_LIVE_' || gen_random_uuid()::text),
    entity_type text NOT NULL CHECK (entity_type IN ('calendar_event','declared_event')),
    entity_id text NOT NULL,
    action text NOT NULL CHECK (action IN ('CREATE','APPROVE','REJECT','CONFIRM_LUNAR','UPDATE_IMPACT','UPDATE_DATES')),
    actor_user_id text NOT NULL REFERENCES raw_users,
    action_timestamp timestamptz NOT NULL DEFAULT clock_timestamp(),
    field_changed text NOT NULL,
    old_value text,
    new_value text,
    comment text
);
CREATE INDEX IF NOT EXISTS event_audit_entity_time ON raw_event_audit_log (entity_type, entity_id, action_timestamp, audit_id);

CREATE TABLE IF NOT EXISTS raw_peak_labels (
    label_id text PRIMARY KEY,
    start_datetime timestamptz NOT NULL,
    end_datetime timestamptz NOT NULL CHECK (end_datetime >= start_datetime),
    bank_id text REFERENCES raw_banks,
    channel payment_channel NOT NULL,
    label_type text NOT NULL CHECK (label_type IN ('pic_événement','pic_inexpliqué','incident_baisse','maintenance')),
    linked_event_id text
);
CREATE INDEX IF NOT EXISTS peak_window ON raw_peak_labels USING gist (tstzrange(start_datetime, end_datetime, '[]'));

CREATE TABLE IF NOT EXISTS transactions_hourly_clean (
    timestamp_hour timestamptz NOT NULL,
    bank_id text NOT NULL REFERENCES raw_banks,
    channel payment_channel NOT NULL,
    is_active boolean NOT NULL,
    is_missing_telemetry boolean NOT NULL,
    tx_count integer CHECK (tx_count >= 0),
    approved_count integer CHECK (approved_count >= 0),
    declined_count integer CHECK (declined_count >= 0),
    amount_dzd numeric(16,2) CHECK (amount_dzd >= 0),
    label_event_peak boolean NOT NULL DEFAULT false,
    label_unexplained_peak boolean NOT NULL DEFAULT false,
    label_maintenance boolean NOT NULL DEFAULT false,
    label_incident_drop boolean NOT NULL DEFAULT false,
    PRIMARY KEY (bank_id, channel, timestamp_hour),
    CHECK (tx_count = approved_count + declined_count),
    CHECK (is_missing_telemetry = (is_active AND tx_count IS NULL)),
    CHECK (is_active OR tx_count IS NULL),
    CHECK (date_trunc('hour', timestamp_hour, 'Africa/Algiers') = timestamp_hour)
);
CREATE INDEX IF NOT EXISTS clean_tx_time ON transactions_hourly_clean (bank_id, timestamp_hour);

CREATE TABLE IF NOT EXISTS forecasts_hourly (
    forecast_run_id uuid NOT NULL,
    run_kind text NOT NULL CHECK (run_kind IN ('replay','november','scenario')),
    forecast_origin timestamptz NOT NULL,
    generated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    horizon_hours smallint NOT NULL CHECK (horizon_hours IN (1,24,168)),
    timestamp_hour timestamptz NOT NULL CHECK (timestamp_hour > forecast_origin),
    bank_id text NOT NULL REFERENCES raw_banks,
    channel payment_channel NOT NULL,
    tx_p10 real NOT NULL CHECK (tx_p10 >= 0),
    tx_p50 real NOT NULL CHECK (tx_p50 >= tx_p10),
    tx_p90 real NOT NULL CHECK (tx_p90 >= tx_p50),
    tx_p99 real NOT NULL CHECK (tx_p99 >= tx_p90),
    approved_p50 real NOT NULL CHECK (approved_p50 BETWEEN 0 AND tx_p50),
    declined_p50 real NOT NULL CHECK (declined_p50 >= 0),
    amount_dzd_p50 double precision NOT NULL CHECK (amount_dzd_p50 >= 0),
    baseline_naive_tx real,
    reference_tx real,
    active_event boolean NOT NULL DEFAULT false,
    top_event_driver text,
    estimated_event_uplift_pct real,
    uplift_p10_pct real,
    uplift_p90_pct real,
    PRIMARY KEY (forecast_run_id, horizon_hours, bank_id, channel, timestamp_hour)
);
CREATE INDEX IF NOT EXISTS forecasts_scope_time ON forecasts_hourly
    (bank_id, channel, timestamp_hour, horizon_hours, generated_at DESC);

CREATE TABLE IF NOT EXISTS alert_rules (
    rule_id bigint GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    bank_id text NOT NULL REFERENCES raw_banks,
    channel payment_channel,
    absolute_tx_per_hour integer CHECK (absolute_tx_per_hour > 0),
    relative_surge_pct real CHECK (relative_surge_pct > 0),
    capacity_warning_pct real CHECK (capacity_warning_pct > 0),
    capacity_critical_pct real CHECK (capacity_critical_pct > 0),
    capacity_high_p90_pct real CHECK (capacity_high_p90_pct > 0),
    capacity_high_p99_pct real CHECK (capacity_high_p99_pct > 0),
    capacity_critical_p90_pct real CHECK (capacity_critical_p90_pct > 0),
    enabled boolean NOT NULL DEFAULT true,
    UNIQUE NULLS NOT DISTINCT (bank_id, channel),
    CHECK (channel IS NULL OR (capacity_warning_pct IS NULL AND capacity_critical_pct IS NULL
        AND capacity_high_p90_pct IS NULL AND capacity_high_p99_pct IS NULL AND capacity_critical_p90_pct IS NULL)),
    CHECK (capacity_critical_pct >= capacity_warning_pct)
);

CREATE TABLE IF NOT EXISTS alerts_log (
    alert_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    forecast_run_id uuid NOT NULL,
    run_kind text NOT NULL CHECK (run_kind IN ('replay','november','scenario')),
    triggered_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    timestamp_hour timestamptz NOT NULL,
    bank_id text NOT NULL REFERENCES raw_banks,
    channel payment_channel,
    horizon_hours smallint NOT NULL CHECK (horizon_hours IN (1,24,168)),
    alert_category text NOT NULL CHECK (alert_category IN ('expected_volume_peak','capacity_overload_risk','unusual_deviation')),
    display_label text NOT NULL,
    priority text NOT NULL CHECK (priority IN ('Medium','Warning','High','Critical')),
    reason text NOT NULL,
    suggested_verification_action text NOT NULL,
    tx_p10 real NOT NULL CHECK (tx_p10 >= 0),
    tx_p90 real NOT NULL CHECK (tx_p90 >= tx_p10),
    top_event_driver text,
    estimated_event_uplift_pct real,
    uplift_p10_pct real,
    uplift_p90_pct real,
    capacity_utilization_p90_pct real,
    capacity_utilization_observed_pct real CHECK (capacity_utilization_observed_pct IS NULL OR
        (capacity_utilization_observed_pct >= 0 AND alert_category = 'capacity_overload_risk' AND channel IS NULL)),
    risk_score real CHECK (risk_score BETWEEN 0 AND 100),
    acknowledged_by text REFERENCES raw_users,
    acknowledged_at timestamptz,
    UNIQUE NULLS NOT DISTINCT (forecast_run_id, bank_id, channel, horizon_hours, timestamp_hour, alert_category),
    CHECK (
        (alert_category = 'expected_volume_peak' AND display_label = 'Expected Volume Peak') OR
        (alert_category = 'unusual_deviation' AND display_label = 'Unusual Deviation') OR
        (alert_category = 'capacity_overload_risk' AND display_label = 'Capacity Overload Risk'
            AND channel IS NULL AND capacity_utilization_p90_pct IS NOT NULL)
    ),
    CHECK (capacity_utilization_p90_pct IS NOT NULL OR
        (display_label || ' ' || reason || ' ' || suggested_verification_action) !~* '(overload|saturation)')
);
CREATE INDEX IF NOT EXISTS alerts_scope_time ON alerts_log (bank_id, timestamp_hour, priority);

CREATE TABLE IF NOT EXISTS cv_metrics (
    metric_id bigint GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    model text NOT NULL,
    fold text NOT NULL,
    horizon_hours smallint NOT NULL CHECK (horizon_hours IN (1,24,168)),
    bank_id text REFERENCES raw_banks,
    channel payment_channel,
    slice text NOT NULL DEFAULT 'all',
    n integer NOT NULL CHECK (n >= 0),
    wape real, mase real, wql real, picp real, peak_recall real,
    peak_precision real, peak_pr_auc real, false_alarm_rate real,
    UNIQUE NULLS NOT DISTINCT (model, fold, horizon_hours, bank_id, channel, slice)
);

CREATE TABLE IF NOT EXISTS calibration_offsets (
    horizon_hours smallint NOT NULL CHECK (horizon_hours IN (1,24,168)),
    bank_id text NOT NULL REFERENCES raw_banks,
    channel payment_channel NOT NULL,
    n integer NOT NULL CHECK (n > 0),
    interval_offset real NOT NULL,
    upper_tail_offset real NOT NULL,
    PRIMARY KEY (horizon_hours, bank_id, channel)
);
