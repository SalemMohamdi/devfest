# Transaction Forecast

DevFest Algiers 2026 · GDG Algiers / SATIM

Forecast payment transaction volumes at +1h, +24h and +168h. The demo follows an event from declaration through review, revised volume estimates, configurable alerts and an immutable audit trail. It uses the supplied synthetic data and Africa/Algiers time (UTC+01:00).

[Technical approach, forecast validation and alert rules](APPROACH.md)

**Team** · Add member names and roles before submission.

**Source project** · [SIDHoussem/devfest-model](https://github.com/SIDHoussem/devfest-model)

**Deployment** · The local Streamlit app runs at `http://127.0.0.1:8501`. Add the hosted demo URL after deployment.

## Install and launch

Use Python 3.11, PostgreSQL 15 or newer, and the seven supplied CSVs. Run the commands from the repository root. [FastAPI and React quick start](README.md)

```powershell
python -m venv .venv-model
.venv-model/Scripts/python.exe -m pip install -r requirements-model.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

On macOS and Linux, replace `.venv-model/Scripts/python.exe` with `.venv-model/bin/python` and use `[ -f .env ] || cp .env.example .env`. Keep credentials in the ignored `.env` file.

### Neon

1. Create or identify the `main` branch. Create `dev-etl` from it. In `.env`, fill the direct owner and pooled `app_user` URLs for both branches and set `APP_DB_PASSWORD`. On a fresh project, form the pooled URL with `app_user`, that password and the Neon pooler hostname. Migration 02 creates the role. Use `sslmode=require` or stronger on both URLs.
2. Run stages 1–2. Create `exp-catboost` as a branch of the verified `dev-etl` and fill its direct and pooled URLs in `.env`.
3. Run stages 3–4. Create `prod-nov2026` as a branch of the verified `exp-catboost` and fill the corresponding URLs.
4. Run stages 5–7. Stage 6 promotes the reference tables, metrics, forecasts and alerts into `main`.

### Local PostgreSQL

Connect to an existing local PostgreSQL instance as its administrator. Create a migration role with `CREATEROLE` and a separate stage database. Use the interactive `psql` command to set its password.

```sql
CREATE ROLE forecast_owner LOGIN CREATEROLE;
\password forecast_owner
CREATE DATABASE tf_dev_etl OWNER forecast_owner;
```

Set `LOCAL_PG_BOOTSTRAP` to the local administrator URL, `LOCAL_DIRECT_URL` to the `forecast_owner` URL, `LOCAL_POOLED_URL` to the `app_user` URL, and `LOCAL_APP_DB_PASSWORD` to the restricted login password. The local URLs can use `/postgres` as a database placeholder. Leave Neon URLs empty to select the local databases. The first stage creates `app_user` with the configured password. Local connectivity uses the same restricted role and explicit transaction contract as Neon.

```powershell
.venv-model/Scripts/python.exe -m notebooks.run 1
.venv-model/Scripts/python.exe -m notebooks.run 2
.venv-model/Scripts/python.exe -m notebooks.local_branch dev-etl exp-catboost
.venv-model/Scripts/python.exe -m notebooks.run 3
.venv-model/Scripts/python.exe -m notebooks.run 4
.venv-model/Scripts/python.exe -m notebooks.local_branch exp-catboost prod-nov2026
.venv-model/Scripts/python.exe -m notebooks.run 5
.venv-model/Scripts/python.exe -m notebooks.run 6
.venv-model/Scripts/python.exe -m notebooks.run 7
.venv-model/Scripts/python.exe -m streamlit run app/app.py --server.address 127.0.0.1
```

For Neon use the same notebook and Streamlit commands, with the Neon branch creation steps above. The notebook runner retains successful cell outputs and creates the stage PNGs. Each stage should pass its checks before the next stage runs. Stage 6 creates the local `main` snapshot automatically.

## Demo journey

1. Select `USR_B01_U01`. In **Event calendar** open **Declare event**. Submit a reviewed synthetic November declaration under `soumis_validation`. A configured Gemini API key enables structured French, English or Darija drafts.
2. Switch to `USR_ADM_00`. In **Validation & audit**, choose the pending submission and approve it. The service writes the revised scenario forecast and any triggered alerts in the same transaction as the approval. An approved private event recalculates only its bank. A central approval of a public event can update every authorized bank, while a bank reviewer refreshes their own bank.
3. Open **Forecast explorer** to inspect P50 and P10–P90. Use the October replay to compare a held-out forecast with observed telemetry. In **Alerts & risk**, inspect the rule, uncertainty range and verification action, and acknowledge the alert after review.
4. In **Model quality**, compare the ensemble with Seasonal Naive and Fourier–Ridge. Switch to BNK_02 to see its private `DEC_0026` event. The BNK_01 role cannot access that event or any BNK_02 transaction, forecast or alert rows.

The account switcher intentionally exposes the 16 fictitious identities for the jury demo. The backend assigns each selected identity a fixed role and bank from the supplied user roster. Enable real authentication before using this UI with private production data.

## Data and modeling

The notebook pipeline builds a continuous 401,400-key panel. It preserves 1,353 active missing-telemetry hours as null. The raw file contains 392 duplicate-group rows, including 196 extra copies. GUICHET has zero volume in 69.06% of all source rows and 69.30% of rows with telemetry. The canonical panel distinguishes pre-launch channels, closed offices and missing telemetry.

The features include local weekday and hour, Sunday-start week-of-month, weekday occurrence within a month, month boundaries, Fourier terms, channel launch age and bank metadata. Comparable observations match the same ordinal weekday and hour one, two, three and twelve months back. A missing fifth occurrence stays null. The model also uses recent same-hour observations from comparable working days or weekend days, plus volume deviations within each bank. Weekly slots, lags, rolling statistics and calendar state all respect the forecast origin. Audit actions after the origin are rolled back. Private declarations affect only the declaring bank.

CatBoost MultiQuantile with Ordered Boosting and one global model per horizon estimates P10, P50, P90 and P99. Four LightGBM quantile heads supply a second model family. Stage 3 fits horizon-specific weights on weighted quantile loss. Companion CatBoost models estimate P50 approvals and amount in DZD. Declines are the estimated total less approvals. The November Parquet export propagates calibrated volume bounds to the companion measures at the modeled median approval rate and DZD per transaction. CQR calibrates the transaction quantiles using signed interval and upper-tail scores per horizon, bank and channel. CatBoost TreeSHAP identifies event-related contributions, and scenario differences carry an estimated range.

| Fold | First target day | Target hours | Main context |
| --- | --- | ---: | --- |
| F1 | 2026-03-01 | 720 | Ramadan and Eid al-Fitr |
| F2 | 2026-06-01 | 720 | Eid al-Adha and summer |
| F3 | 2026-09-01 | 720 | School return and billing |
| F4 | 2026-10-01 | 720 | Final held-out month |

Training labels stop by the first forecast origin of each fold. MASE uses the mean 168-hour seasonal-naive absolute error from that fold's training data for each series. WAPE handles zero-volume hours, WQL measures probabilistic error, and PICP evaluates P10–P90 coverage. Peak metrics include recall, precision, average precision and false-alarm rate. October intervals use September conformity scores and account for structural zero hours. Production calibration uses all four out-of-fold sets.

The primary October holdout tests the MASE and coverage targets at each horizon. The notebook reports every fold and the mean across folds alongside that holdout.

| October holdout | WAPE | MASE | P10–P90 coverage |
| --- | ---: | ---: | ---: |
| +1h | 17.82% | 0.620 | 80.04% |
| +24h | 18.26% | 0.634 | 80.64% |
| +168h | 18.51% | 0.642 | 81.32% |

The uncalibrated ensemble's mean MASE across all four folds is 0.676 at +1h, 0.730 at +24h and 0.810 at +168h. March is the hardest holdout, with +168h WAPE of 31.22%. October peak recall at the original +35% benchmark threshold ranges from 7.8% to 11.6%.

### Tune and evaluate

Run the tuning notebook after the seven notebook stages have produced their models, validation caches and main database.

```powershell
.venv-model/Scripts/python.exe -m notebooks.run tuning
```

The notebook evaluates 321 configurations using saved CatBoost and LightGBM boosting checkpoints, blend weights, learned peak classifiers and alert score cutoffs. March, June and September determine the choices. October evaluates the fixed settings. Each successful run retains one bundle and the scorecards, then removes the trial folders. [Tuning report](models/tuning/best/report.md)

The tuned October volume detector achieved 22.1%–22.4% recall, 57.3%–65.6% precision and 1.86%–2.69% false alarms across the three horizons. The tuned capacity benchmark detected 22 of 23 capacity-positive bank-hours at each horizon, with 2.22%–2.42% false alarms. The two tuned forecast horizons with slightly higher October WAPE were +1h and +168h. Model quality displays the tuned benchmark with F1. The running demo serves the verified release and uses the bank's configured alert thresholds.

### Evaluate the other validation months

```powershell
.venv-model/Scripts/python.exe -m notebooks.run monthly
```

The monthly notebook evaluates March, June and September at all three horizons. It chooses each month's settings using observations available by that month's first forecast origin. February 4–21 supplies the first calibration window. The report includes forecast error, interval coverage, volume-peak and bank-capacity detection, confusion counts and comparisons with the original models and default alert rules. The tuned benchmarks are available under the corresponding fold in Model quality. [Monthly evaluation](reports/monthly/README.md)

### Generate bank forecast plots and feature rankings

```powershell
.venv-model/Scripts/python.exe -m notebooks.run test-plots
```

The notebook creates one +24h forecast chart per demo bank across three holdout months. It also reports October forecast errors, alert detection at 30%, and the strongest P50 inputs by mean absolute TreeSHAP contribution. [Feature analysis, errors, and test plots](<test plots/README.md>)

### Evaluate and refresh the observed anomaly replay

```powershell
.venv-model/Scripts/python.exe -m notebooks.run 5
.venv-model/Scripts/python.exe -c "from notebooks._publish import publish_replay; print(publish_replay())"
```

Stage 5 uses the saved models and tunes the observed alarm rule on March, June, and September at +1h, +24h, and +168h. It evaluates the selected thresholds on October. The second command promotes the verified October replay into an existing dashboard database. For a fresh installation, Stage 6 promotes it with the November forecasts. [Forecast and alarm metrics](reports/observed_anomaly/README.md)

## Database and assistant

The dashboard connects as `app_user` using the pooled endpoint. It sets role, bank and account ID transaction-locally. PostgreSQL forces RLS on all tenant tables. The server checks the selected bank on each scoped request, and queries and model output writes run within that account's transaction. Migration and promotion connections use the separate owner role.

A Gemini request produces either an event draft or a choice among predefined read-only reports. Model output is JSON-schema validated. Report SQL uses server-defined, parameterized queries under the current user’s RLS context. The application renders the response from those rows with source identifiers and available uncertainty ranges. Submit and approve are explicit UI actions.

Channel rules trigger an **Expected Volume Peak** when P50 reaches 30% above the recent same-weekday, same-hour median, or reaches a configured absolute threshold. On an existing database, apply migration 04 with the central administrator context to move channel rules from the former 35% default to 30%. Bank-level **Capacity Overload Risk** compares forecasts and complete observed totals against `capacity_tx_per_hour`. Observed volume can trigger the configured warning and raises Critical at 100% of nominal hourly capacity. The replay shows observed utilization alongside the estimated P90 utilization. Alert acknowledgement records who reviewed the alert. Operational actions remain with humans.

**Unusual Deviation** compares observed volume with its forecast and recent operating history. Critical takes precedence when actual volume exceeds P99 or the residual z-score exceeds 3. For Warning and High, the base volume floor is 122.5% of the preceding 28 days' open-hour P75. Each percentage point of complete observed bank utilization above 55% lowers that floor by one percentage point. The channel must also exceed 95% of P50, exceed 110% of the recent same-weekday, same-hour median, or reach 130% of its recent P75. A qualifying alert is High when volume exceeds P50 by more than 30% and the anomaly streak has reached two hours. Streaks reset at a normal or missing hour and are tracked by bank, channel, and horizon.

Stage 5 plots the precision–recall curves for forecast-based peaks and for bank-hours above 80% of nominal capacity. On complete historical bank-hours, mean decline rate was 4.46% through 80% utilization and 8.82% above it.

## Limitations

- November observations are held by the jury. Longer November windows reuse earlier weekly slots when an observed lag would fall beyond 31 October. The app labels retrospective approvals as scenario estimates.
- The historic lunar confirmation audit supplies the previous status and omits prior numeric confidence. A fixed 0.65 prior represents the historical estimate before confirmation.
- Hourly dependence and regime shifts affect conformal coverage. Channel quantile sums used for bank capacity checks are planning approximations. SHAP and event scenarios estimate model associations.
- Approved bank actions refresh the edited event window. Threshold changes apply to the next scenario refresh. October replay uses the pre-October holdout models. The synthetic feed has no external payment connection.

## Verification

All seven notebooks passed on local PostgreSQL 16. The current November run and October replay each contain 54,000 estimates. The tuned October run includes 5,181 observed anomaly alerts across the three horizons. Stage 6 generated 3,469 November alerts, and reapplying the 30% channel rule added 974 Expected Volume Peak alerts. The Stage 6 scoped refresh took 0.714 seconds for 870 forecast rows. Stage 7 exercised all 16 accounts, the five dashboard views and the audited declaration-to-alert workflow. The seven stages generated 26 diagnostic PNGs at 150 DPI.

The Neon branches and live Gemini API call require credentials in `.env`. The local verification used a structured Gemini response fixture to exercise draft validation, read-only reports and bank scope checks.

## AI disclosure

OpenAI Codex (GPT-6) assisted with implementation, debugging and documentation. Google Gemini through the `google-genai` SDK supplies structured drafts and report selection when configured. The runtime model defaults to `gemini-2.5-flash`. Statistical forecasts use CatBoost and LightGBM.
