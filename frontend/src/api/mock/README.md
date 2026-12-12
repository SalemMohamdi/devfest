# Mock API responses (owner: M4)

Generated from the real CSVs by `python scripts/make_mocks.py` (re-run it after a contract change; never edit the JSON by hand).
Shapes = ARCHITECTURE.md §7. Files with `"_mock": true` contain invented forecast/metric numbers. Everything else is real data.
The mock viewer is **USR_B01_U01** (bank user, BNK_01), except the files marked *(central admin)*.

| Endpoint | File |
|---|---|
| `POST /auth/login` | `auth_login.json` |
| `GET /auth/me` | `auth_me.json` |
| `GET /auth/demo-accounts` | `auth_demo_accounts.json` |
| `GET /meta` | `meta.json` |
| `GET /banks` | `banks.json` *(central admin: all 5)* |
| `GET /history` | `history.json` (BNK_01, ALL channels, last 14 days, `null` = feed gap) |
| `GET /forecasts` | `forecasts.json` (BNK_01, after the demo event DEC_0051 is approved → peak on Nov 5) |
| `GET /forecasts?scenario=true` | `forecasts_scenario.json` (before approval, with the "if approved" curve in `scenario_yhat`) |
| `GET /forecasts?bank_id=BNK_02` | `forecasts_bnk02.json` *(central admin / BNK_02 user)* |
| `GET /forecasts/summary` | `forecasts_summary.json` |
| `POST /forecasts/run` | `forecast_run.json` |
| `GET /events` | `events.json` (Oct–Dec 2026, what a BNK_01 user may see, incl. demo event DEC_0051 `en_attente`) |
| `GET /events/{id}` | `event_detail.json` |
| `POST /events` | `event_create_response.json` |
| `GET /events/pending` | `events_pending.json` *(central admin)* |
| `GET /events/{id}/approval-preview` | `forecasts_scenario.json` for DEC_0051 (bank totals, with a `during` phase), empty points for other mock events |
| `GET /events/{id}/what-if` | `forecasts_scenario.json` with mock removal, rescheduling and impact examples for CAL_0010 in BNK_01 |
| `GET /events/{id}/history` | `event_history.json` (DEC_0014) |
| `GET /alerts` | `alerts.json` (covers every priority and every status) |
| `GET /audit` | `audit.json` (newest first, 60 rows) |
| `GET /model/metrics` | `model_metrics.json` (baseline numbers are real, model numbers are placeholders) |
| `GET /admin/users` | `admin_users.json` |
| `GET /admin/categories` | `admin_categories.json` |
| `GET /admin/alert-rules` | `admin_alert_rules.json` |
| `GET /admin/validation-rules` | `admin_validation_rules.json` |
| `GET /wall` | `wall.json` |
