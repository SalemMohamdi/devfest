# Transaction Forecast · Technical approach

*DevFest Algiers 2026 · GDG Algiers / SATIM*

The platform estimates hourly payment volume at **+1h, +24h and +168h** for five banks and five channels. Each forecast carries uncertainty bounds. Operators can compare expected peaks with observed volume and bank capacity, then review alerts and event approvals in Streamlit.

[Data and features](#data-and-features) · [Forecast model](#forecast-model) · [Alert rules](#alert-rules) · [Evaluation](#evaluation) · [Event workflow](#event-workflow-and-access) · [Reproduction](#reproduction)

## System flow

```mermaid
flowchart TD
    T["Synthetic hourly transactions"] --> P["Canonical bank and channel panel"]
    E["Calendar, declarations and audit log"] --> F["Features at the forecast origin"]
    P --> F
    F --> M["CatBoost and LightGBM quantiles"]
    M --> C["Conformal calibration"]
    C --> A["Forecasts and alert rules"]
    P -->|"Observed hours"| A
    A --> S["PostgreSQL and Streamlit"]
```

## Data and features

The supplied synthetic history runs from **1 January 2025 to 31 October 2026**. Ingestion deduplicates observations and aligns them to a **401,400-row** hourly panel across the 25 bank–channel series. Timestamps use `Africa/Algiers` (UTC+01:00). Missing telemetry stays null. Channel launch dates and branch opening hours identify structural zero-volume periods. [Data dictionary](data/data_dictionary.md)

| Signal | How the pipeline uses it |
| --- | --- |
| Local seasonality | Hour, weekday, Friday–Saturday weekend, week of month, month boundaries and Fourier terms. |
| Comparable hours | The same weekday and hour in recent weeks and the same ordinal weekday and hour in earlier months. A missing fifth weekday stays null. |
| Recent activity | Horizon-safe transaction lags, rolling volume statistics, decline rates and activity relative to each bank’s usual volume. |
| Bank and channel metadata | Channel launch age, channel mix, regional weights, growth and nominal hourly capacity. |
| Events | Calendar and declaration type, impact, confidence and proximity. Audit records reconstruct which event version was available at each forecast origin. |

Event features respect approval, timing and visibility. A private declaration affects its own bank. Estimated event dates carry a confidence weight. [Feature construction](app/features.py) · [Event reconstruction](app/events.py)

## Forecast model

1. **Compare with simple baselines.** Seasonal Naive uses the comparable hour from the previous week, with a fallback for unavailable history. Fourier–Ridge models daily and weekly seasonality.
2. **Fit one ensemble per horizon.** A global CatBoost MultiQuantile model with Ordered Boosting predicts P10, P50, P90 and P99 together. Four LightGBM quantile models add a second estimate for each horizon. The blend weights use weighted quantile loss on validation data.
3. **Calibrate the quantiles.** Conformalized Quantile Regression (CQR) estimates interval and upper-tail adjustments from earlier validation residuals by bank, channel and horizon. The serving code enforces nonnegative, ordered quantiles and zero estimates for closed or inactive channels.

**P50** is the median estimate. **P10–P90** is the central prediction band with nominal 80% coverage. **P99** provides an upper-tail estimate for risk rules. Companion models estimate approved volume and value in DZD. Estimated declines equal total volume less approvals. [Training notebook](notebooks/stage_3_train_catboost_lgbm.ipynb) · [Serving code](app/model_runtime.py)

## Alert rules

| Alert | Scope and trigger |
| --- | --- |
| **Expected Volume Peak** | A channel’s estimated P50 reaches the configured absolute threshold or is at least **30% above** its recent same-weekday, same-hour median under the default channel rule. |
| **Capacity Overload Risk** | Bank-wide forecast quantiles and complete observed hourly totals are compared with the bank’s nominal capacity in transactions per hour. An actual total at the configured warning level, **75%** by default, can trigger Medium. An actual total at **100%** triggers Critical for human verification. |
| **Unusual Deviation** | A channel’s observed volume is compared with forecasts and recent operating history. A Critical alert takes precedence when actual volume exceeds P99 or the residual z-score exceeds 3. |

**Forecast capacity thresholds.** With the default bank settings, Medium starts at P90 of 75% utilization. High starts at P90 of 85% or P99 of 95%. Critical starts at P50 of 95% or P90 of 100%. Each comparison uses nominal bank capacity as its denominator. The observed comparison uses all five channels, with zero for known inactive channels. Missing active-channel telemetry leaves observed utilization unavailable. Summed channel quantiles are planning estimates of bank load.

**Capacity context for deviations.** Warning and High start with a floor of **122.5%** of the channel’s open-hour P75 over the preceding 28 days. Each percentage point of complete observed bank utilization above **55%** reduces that floor by one percentage point. A channel also needs volume above 95% of P50, above 110% of its recent comparable-hour median, or at least 130% of its recent P75. High requires a deviation above 30% from P50 and a streak of at least two triggered hours. [Alert implementation](app/alerts.py) · [Selected policy](reports/observed_anomaly/selected_policy.json)

Making 80% bank utilization a requirement for channel alarms reduced October peak recall to **1.94%–2.20%** in testing. Capacity enters the channel rule as supporting evidence. [Alarm tuning report](reports/observed_anomaly/README.md)

## Evaluation

Chronological replays use the first 720 hours of **March, June, September and October 2026**. Training and calibration use telemetry available by the relevant forecast origin. Earlier months inform alarm tuning, and October provides the holdout. [Validation notebook](notebooks/stage_4_validation_and_cqr.ipynb) · [Alarm evaluation notebook](notebooks/stage_5_alerts_and_overload_risk.ipynb)

### Forecast accuracy under a monthly cutoff

The frozen replay used the saved October checkpoints and September calibration. It rebuilt the features for **1–30 October** with telemetry cut off at **30 September 2026, 23:00**. Events were reconstructed at the forecast origin, following the November pipeline. The rolling replay used observations available at each forecast origin. Both scores cover the same **17,915 observed bank–channel hours** per horizon.

| Horizon | Rolling WAPE | Frozen WAPE | Frozen MASE | Frozen P10–P90 coverage |
| --- | ---: | ---: | ---: | ---: |
| +1h | 17.82% | 22.46% | 0.780 | 72.34% |
| +24h | 18.26% | 19.77% | 0.690 | 77.77% |
| +168h | 18.51% | 19.23% | 0.671 | 79.64% |

The frozen weekly baseline had **28.72% WAPE**. WAPE divides total absolute P50 error by total observed volume. MASE scales each series’ errors by its training seasonal-naive error. Coverage is the share of observations within P10–P90. [Rolling forecast metrics](reports/observed_anomaly/forecast_metrics.csv)

### October alarm performance

The channel benchmark combines annotated event peaks and observed open hours at or above the series’ training P95. The bank benchmark evaluates **forecast alarms** against observed utilization above 80% on complete bank-hours. Recall is the fraction of benchmark positives caught. False-alarm rate (FAR) is the fraction of benchmark-negative hours flagged.

| Horizon | Channel recall | Channel FAR | Bank forecast recall | Bank forecast FAR |
| --- | ---: | ---: | ---: | ---: |
| +1h | 56.05% | 4.34% | 100% (23/23) | 5.73% |
| +24h | 56.68% | 3.99% | 100% (23/23) | 7.30% |
| +168h | 55.05% | 3.49% | 100% (23/23) | 8.31% |

Of 3,583 complete October bank-hours, 50 reached the observed warning level and zero reached nominal capacity. The 100% trigger was verified with test fixtures. [Full scorecards, confusion counts and capacity evidence](reports/observed_anomaly/README.md)

### November submission

The November run covers **720 target hours × 25 series × 3 horizons**, for **54,000 forecast rows**. Transaction telemetry stops on **31 October 2026**. The pipeline substitutes recent comparable weekly slots when a lag falls beyond the cutoff. SATIM holds the November observations and can match forecast rows to actual volume by bank, channel and target hour, then score each horizon separately. The October figures above are historical backtest results. [November forecast notebook](notebooks/stage_6_final_retrain_and_nov2026.ipynb)

## Event workflow and access

1. A bank user declares an event with a time window, channels, impact and visibility.
2. An authorized reviewer approves it. The app records the decision in the audit trail and refreshes forecasts and alerts for the affected scope.
3. The dashboard displays the revised P50, uncertainty band and alert evidence. Operators acknowledge alerts and decide how to respond.

CatBoost TreeSHAP ranks event-related features behind the estimates. The scenario preview compares forecasts under different event inputs. The difference estimates how the model responds to the declaration.

![BNK_04 ECOMMERCE scenario chart showing the published median and the modeled median for DEC_0043 with its P10–P90 band](plots/stage_6/04_whatif_event_impact_demo.png)

*Figure 1. Preview of a pending event for BNK_04 ECOMMERCE. Both curves are model estimates.*

PostgreSQL enforces tenant access through row-level security. The dashboard connects as the restricted `app_user` role and sets the user role and bank scope for each transaction. The optional Gemini assistant prepares event drafts and selects predefined read-only reports. A human submits or approves event changes. Deployment can use Neon, and the demo was verified on local PostgreSQL. [Database policies](sql/02_rls_policies.sql) · [Verification notebook](notebooks/stage_7_demo_verification_and_report.ipynb)

## Reproduction

Follow the setup in the model README, then run notebook stages **1–7** from the repository root. Stages 1–2 prepare the panel and features, 3–4 train and validate, 5 evaluates alerts, 6 generates November forecasts, and 7 checks the demo workflow and access controls. [Installation and launch](README-model.md#install-and-launch)

- Monthly results and detailed model comparisons [Monthly evaluation](reports/monthly/README.md)
- Sample bank forecasts and feature contributions [Bank test plots](<test plots/README.md>)
