-- Existing databases need Warning as an observed-anomaly priority.
ALTER TABLE alerts_log
    DROP CONSTRAINT IF EXISTS alerts_log_priority_check,
    ADD CONSTRAINT alerts_log_priority_check CHECK (priority IN ('Medium','Warning','High','Critical'));
