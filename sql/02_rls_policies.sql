DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'app_user') THEN
        CREATE ROLE app_user LOGIN NOINHERIT NOCREATEDB NOCREATEROLE;
    END IF;
END $$;

CREATE OR REPLACE FUNCTION app_role() RETURNS text
LANGUAGE sql STABLE PARALLEL SAFE AS $$
    SELECT nullif(current_setting('app.current_role', true), '')
$$;
CREATE OR REPLACE FUNCTION app_bank() RETURNS text
LANGUAGE sql STABLE PARALLEL SAFE AS $$
    SELECT nullif(current_setting('app.current_bank_id', true), '')
$$;
CREATE OR REPLACE FUNCTION app_actor() RETURNS text
LANGUAGE sql STABLE PARALLEL SAFE AS $$
    SELECT nullif(current_setting('app.current_user_id', true), '')
$$;
CREATE OR REPLACE FUNCTION app_can_access_bank(tenant text) RETURNS boolean
LANGUAGE sql STABLE PARALLEL SAFE AS $$
    SELECT coalesce(app_role() = 'administrateur_central' OR
        (app_role() IN ('administrateur_banque', 'utilisateur_banque') AND app_bank() = tenant), false)
$$;
CREATE OR REPLACE FUNCTION app_can_manage_bank(tenant text) RETURNS boolean
LANGUAGE sql STABLE PARALLEL SAFE AS $$
    SELECT coalesce(app_role() = 'administrateur_central' OR
        (app_role() = 'administrateur_banque' AND app_bank() = tenant), false)
$$;

DO $$
DECLARE
    tenant_table text;
BEGIN
    FOREACH tenant_table IN ARRAY ARRAY['raw_users', 'raw_transactions_hourly', 'raw_declared_events',
        'raw_event_audit_log', 'raw_peak_labels', 'transactions_hourly_clean', 'forecasts_hourly',
        'alerts_log', 'alert_rules', 'cv_metrics', 'calibration_offsets'] LOOP
        EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', tenant_table);
        EXECUTE format('ALTER TABLE public.%I FORCE ROW LEVEL SECURITY', tenant_table);
        EXECUTE format('DROP POLICY IF EXISTS tenant_read ON public.%I', tenant_table);
        EXECUTE format('DROP POLICY IF EXISTS tenant_insert ON public.%I', tenant_table);
        EXECUTE format('DROP POLICY IF EXISTS tenant_update ON public.%I', tenant_table);
    END LOOP;
    FOREACH tenant_table IN ARRAY ARRAY['raw_transactions_hourly', 'transactions_hourly_clean',
        'forecasts_hourly', 'alerts_log', 'cv_metrics', 'calibration_offsets'] LOOP
        EXECUTE format('CREATE POLICY tenant_read ON public.%I FOR SELECT USING (app_can_access_bank(bank_id))', tenant_table);
        EXECUTE format('CREATE POLICY tenant_insert ON public.%I FOR INSERT WITH CHECK (app_can_access_bank(bank_id))', tenant_table);
        EXECUTE format('CREATE POLICY tenant_update ON public.%I FOR UPDATE USING (app_can_access_bank(bank_id))
            WITH CHECK (app_can_access_bank(bank_id))', tenant_table);
    END LOOP;
END $$;

CREATE POLICY tenant_read ON raw_users FOR SELECT USING (
    app_role() = 'administrateur_central' OR (app_can_access_bank(bank_id) AND user_id = app_actor()));
CREATE POLICY tenant_insert ON raw_users FOR INSERT WITH CHECK (app_role() = 'administrateur_central');

CREATE POLICY tenant_read ON raw_declared_events FOR SELECT USING (
    app_can_access_bank(bank_id) OR
    (app_role() IN ('administrateur_banque','utilisateur_banque') AND app_bank() IS NOT NULL
        AND visibility IN ('publié_immédiatement','soumis_validation') AND validation_status = 'approuvé'));
CREATE POLICY tenant_insert ON raw_declared_events FOR INSERT WITH CHECK (app_can_access_bank(bank_id));
CREATE POLICY tenant_update ON raw_declared_events FOR UPDATE USING (
    app_can_manage_bank(bank_id) OR (app_can_access_bank(bank_id) AND created_by = app_actor()
        AND validation_status = 'en_attente'))
    WITH CHECK (app_can_access_bank(bank_id));

CREATE POLICY tenant_read ON raw_event_audit_log FOR SELECT USING (
    app_role() = 'administrateur_central' OR
    (entity_type = 'calendar_event' AND app_role() IN ('administrateur_banque','utilisateur_banque')
        AND app_bank() IS NOT NULL)
    OR (entity_type = 'declared_event' AND EXISTS (
        SELECT 1 FROM raw_declared_events d WHERE d.declared_event_id = raw_event_audit_log.entity_id)));
CREATE POLICY tenant_insert ON raw_event_audit_log FOR INSERT WITH CHECK (
    app_role() = 'administrateur_central' OR (entity_type = 'declared_event' AND actor_user_id = app_actor()
        AND EXISTS (SELECT 1 FROM raw_declared_events d WHERE d.declared_event_id = raw_event_audit_log.entity_id
            AND app_can_access_bank(d.bank_id))));
CREATE POLICY tenant_read ON raw_peak_labels FOR SELECT USING (
    app_can_access_bank(bank_id) OR (bank_id IS NULL AND app_bank() IS NOT NULL
        AND app_role() IN ('administrateur_banque','utilisateur_banque')));
CREATE POLICY tenant_insert ON raw_peak_labels FOR INSERT WITH CHECK (app_role() = 'administrateur_central');

CREATE POLICY tenant_read ON alert_rules FOR SELECT USING (app_can_access_bank(bank_id));
CREATE POLICY tenant_insert ON alert_rules FOR INSERT WITH CHECK (app_can_manage_bank(bank_id));
CREATE POLICY tenant_update ON alert_rules FOR UPDATE USING (app_can_manage_bank(bank_id))
    WITH CHECK (app_can_manage_bank(bank_id));

CREATE OR REPLACE FUNCTION app_guard_declaration() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
BEGIN
    IF NOT app_can_access_bank(NEW.bank_id) OR app_actor() IS NULL THEN
        RAISE EXCEPTION 'Declaration is outside the signed-in account scope' USING ERRCODE = '42501';
    END IF;
    IF TG_OP = 'INSERT' THEN
        NEW.created_by := app_actor();
        NEW.declared_at := clock_timestamp();
        NEW.validation_status := CASE WHEN NEW.visibility = 'soumis_validation' THEN 'en_attente' ELSE 'approuvé' END;
        NEW.validated_by := NULL;
        NEW.validated_at := NULL;
        IF NEW.validation_status = 'approuvé' THEN
            NEW.validated_by := app_actor();
            NEW.validated_at := NEW.declared_at;
        END IF;
    ELSE
        IF (NEW.declared_event_id, NEW.bank_id, NEW.created_by, NEW.declared_at, NEW.title,
            NEW.event_type, NEW.visibility, NEW.channels_concerned, NEW.description)
          IS DISTINCT FROM
           (OLD.declared_event_id, OLD.bank_id, OLD.created_by, OLD.declared_at, OLD.title,
            OLD.event_type, OLD.visibility, OLD.channels_concerned, OLD.description) THEN
            RAISE EXCEPTION 'Only dates, impact and validation can be amended' USING ERRCODE = '42501';
        END IF;
        NEW.validated_by := OLD.validated_by;
        NEW.validated_at := OLD.validated_at;
        IF NEW.validation_status IS DISTINCT FROM OLD.validation_status THEN
            IF NOT app_can_manage_bank(NEW.bank_id) OR OLD.validation_status <> 'en_attente'
                OR NEW.validation_status NOT IN ('approuvé','rejeté') THEN
                RAISE EXCEPTION 'This account cannot make that validation decision' USING ERRCODE = '42501';
            END IF;
            NEW.validated_by := app_actor();
            NEW.validated_at := clock_timestamp();
        END IF;
    END IF;
    RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION app_audit_declaration() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
DECLARE
    actor text := app_actor();
BEGIN
    IF TG_OP = 'INSERT' THEN
        INSERT INTO raw_event_audit_log (entity_type, entity_id, action, actor_user_id, action_timestamp, field_changed, new_value)
        VALUES ('declared_event', NEW.declared_event_id, 'CREATE', actor, NEW.declared_at,
            'validation_status', NEW.validation_status);
        RETURN NULL;
    END IF;
    IF NEW.start_datetime IS DISTINCT FROM OLD.start_datetime THEN
        INSERT INTO raw_event_audit_log (entity_type, entity_id, action, actor_user_id, field_changed, old_value, new_value)
        VALUES ('declared_event', NEW.declared_event_id, 'UPDATE_DATES', actor, 'start_datetime',
            OLD.start_datetime::text, NEW.start_datetime::text);
    END IF;
    IF NEW.end_datetime IS DISTINCT FROM OLD.end_datetime THEN
        INSERT INTO raw_event_audit_log (entity_type, entity_id, action, actor_user_id, field_changed, old_value, new_value)
        VALUES ('declared_event', NEW.declared_event_id, 'UPDATE_DATES', actor, 'end_datetime',
            OLD.end_datetime::text, NEW.end_datetime::text);
    END IF;
    IF NEW.declared_impact IS DISTINCT FROM OLD.declared_impact THEN
        INSERT INTO raw_event_audit_log (entity_type, entity_id, action, actor_user_id, field_changed, old_value, new_value)
        VALUES ('declared_event', NEW.declared_event_id, 'UPDATE_IMPACT', actor, 'declared_impact',
            OLD.declared_impact, NEW.declared_impact);
    END IF;
    IF NEW.validation_status IS DISTINCT FROM OLD.validation_status THEN
        INSERT INTO raw_event_audit_log (entity_type, entity_id, action, actor_user_id, action_timestamp,
            field_changed, old_value, new_value)
        VALUES ('declared_event', NEW.declared_event_id,
            CASE WHEN NEW.validation_status = 'approuvé' THEN 'APPROVE' ELSE 'REJECT' END,
            actor, NEW.validated_at, 'validation_status', OLD.validation_status, NEW.validation_status);
    END IF;
    RETURN NULL;
END $$;
REVOKE EXECUTE ON FUNCTION app_audit_declaration() FROM PUBLIC;

CREATE OR REPLACE FUNCTION app_audit_immutable() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'The audit log is append-only' USING ERRCODE = '42501';
END $$;

DROP TRIGGER IF EXISTS declaration_guard ON raw_declared_events;
CREATE TRIGGER declaration_guard BEFORE INSERT OR UPDATE ON raw_declared_events
    FOR EACH ROW EXECUTE FUNCTION app_guard_declaration();
DROP TRIGGER IF EXISTS declaration_audit ON raw_declared_events;
CREATE TRIGGER declaration_audit AFTER INSERT OR UPDATE ON raw_declared_events
    FOR EACH ROW EXECUTE FUNCTION app_audit_declaration();
DROP TRIGGER IF EXISTS audit_immutable ON raw_event_audit_log;
CREATE TRIGGER audit_immutable BEFORE UPDATE OR DELETE ON raw_event_audit_log
    FOR EACH ROW EXECUTE FUNCTION app_audit_immutable();

GRANT USAGE ON SCHEMA public TO app_user;
GRANT SELECT ON raw_banks, raw_users, raw_transactions_hourly, raw_calendar_events, raw_declared_events,
    raw_event_audit_log, raw_peak_labels, transactions_hourly_clean, forecasts_hourly, alert_rules,
    alerts_log, cv_metrics, calibration_offsets TO app_user;
GRANT INSERT ON raw_declared_events, forecasts_hourly, alerts_log, alert_rules TO app_user;
GRANT UPDATE (start_datetime, end_datetime, declared_impact, validation_status) ON raw_declared_events TO app_user;
GRANT UPDATE (absolute_tx_per_hour, relative_surge_pct, capacity_warning_pct, capacity_critical_pct, enabled)
    ON alert_rules TO app_user;
GRANT UPDATE (acknowledged_by, acknowledged_at) ON alerts_log TO app_user;
