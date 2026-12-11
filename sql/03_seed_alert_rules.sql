INSERT INTO alert_rules (bank_id, channel, relative_surge_pct)
SELECT bank_id, c.channel, 30
FROM raw_banks CROSS JOIN unnest(ARRAY['TPE','GAB','ECOMMERCE','MOBILE','GUICHET']) AS c(channel)
ON CONFLICT (bank_id, channel) DO NOTHING;

INSERT INTO alert_rules (
    bank_id, relative_surge_pct, capacity_warning_pct, capacity_critical_pct, capacity_high_p90_pct,
    capacity_high_p99_pct, capacity_critical_p90_pct
)
SELECT bank_id, 35, 75, 95, 85, 95, 100
FROM raw_banks
ON CONFLICT (bank_id, channel) DO NOTHING;
