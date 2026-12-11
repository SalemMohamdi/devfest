-- Store observed bank utilization alongside the forecast evidence.
ALTER TABLE alerts_log ADD COLUMN IF NOT EXISTS capacity_utilization_observed_pct real
    CHECK (capacity_utilization_observed_pct IS NULL OR
        (capacity_utilization_observed_pct >= 0 AND alert_category = 'capacity_overload_risk' AND channel IS NULL));
