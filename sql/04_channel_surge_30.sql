-- Apply to databases seeded with the previous channel default.
UPDATE alert_rules
SET relative_surge_pct = 30
WHERE channel IS NOT NULL
  AND relative_surge_pct = 35;
