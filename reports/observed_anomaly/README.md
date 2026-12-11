# Forecast and observed anomaly evaluation

Stage 5 runs the saved CatBoost and LightGBM ensemble on the first 720 target hours of March, June, September, and October 2026. Each prediction uses the forecast available at its +1h, +24h, or +168h origin. Pooled metrics use the combined observations from all four windows.

## Why precision and recall were low

The original 30% relative-error trigger alone accounted for 1,114 of 1,263 false alarms at +1h, 1,096 of 1,233 at +24h, and 946 of 1,109 at +168h in October. A small increase in transactions can exceed 30% when the P50 forecast is low. About 91%–92% of the benchmark peaks missed by the original rule fell inside the estimated P10–P90 band. The benchmark includes calendar and declared event peaks, so it includes high-volume hours the model already anticipated.

## Tuning

Stage 5 evaluated 240 variations of the percentage and z-score rule, 5,000 variations with a recent-volume requirement, and 11,520 variations that also tested bank utilization as context. The search used March, June, and September only. It selected a common policy by mean F1 across the horizons with a 5% development FAR target per horizon, pooling the three development months. October evaluated the selected settings.

For Warning and High, the selected rule starts with a floor of 122.5% of the channel's rolling open-hour P75. Each percentage point of complete observed bank utilization above 55% lowers that floor by one percentage point. The channel must also exceed 95% of P50, exceed 110% of its recent same-weekday, same-hour median, or reach 130% of its recent P75. The rolling reference uses the 28 days preceding the forecast origin, with at least 64 observed open hours. The same-hour median comes from available comparisons across four prior weeks. High requires a more than 30% excess against P50 and at least two consecutive flagged hours. Critical takes precedence when actual exceeds P99 or its residual z-score exceeds 3.

Requiring the bank to be above 80% capacity for every channel alarm reduced October recall for the prior tuned rule to 1.94%–2.20%. Only 58 benchmark peak hours at each horizon coincided with a bank above that threshold.

Conformal calibration and residual scales use earlier predictions whose observations were complete by the first forecast origin. March uses the February 4–21 pilot validation window. Each other fold uses the preceding validation window, with September clipped to the October cutoff for each horizon. The z-score divides the observed minus predicted P50 volume by the sample standard deviation of those residuals on open hours, grouped by bank, channel, and horizon.

## October holdout

| Horizon | Precision prior → revised | Recall prior → revised | F1 prior → revised | FAR prior → revised |
| --- | ---: | ---: | ---: | ---: |
| +1h | 66.04% → 67.44% | 54.28% → 56.05% | 0.596 → 0.612 | 4.47% → 4.34% |
| +24h | 67.96% → 69.58% | 54.82% → 56.68% | 0.607 → 0.625 | 4.16% → 3.99% |
| +168h | 71.23% → 71.89% | 53.52% → 55.05% | 0.611 → 0.623 | 3.50% → 3.49% |

Across the four months pooled, the revised rule reached 74.26%–75.71% precision and 44.49%–45.19% recall. Pooled FAR was 4.55%–4.80%. Additional checks across the full May and August windows used the earlier saved checkpoints and the same April and July calibration windows. Recall rose by 0.88–1.75 percentage points and precision fell by 0.79–1.70 points. F1 improved at all three horizons in both months.

Forecast metrics use all 17,915 bank-and-channel hours with observations per horizon. October WAPE was 17.82%, 18.26%, and 18.51% at +1h, +24h, and +168h. WAPE divides total absolute error by total actual volume. MASE scales errors by the series' 168-hour seasonal-naive training error. The forecast CSV includes weighted quantile loss, bias, R², and coverage.

Alarm metrics use the 15,484 observed open hours per horizon. Warning, High, and Critical all count as alarms. The positive class is a peak proxy combining annotated event peaks and hours with volume at or above the series' training P95. The false-alarm rate is FP ÷ (FP + TN). The alarm CSV also gives TP, FP, TN, FN, specificity, accuracy, and average precision using the ordered severity levels.

The four folds contain zero annotated unexplained-spike hours. Operational anomaly precision, recall, and FAR require labels that cover ordinary as well as anomalous hours. In a separate out-of-sample replay using the March checkpoints, the detector flagged every hour of the three-hour BNK_02 ECOMMERCE spike on April 30 to May 1 at all three horizons. +1h flagged one High and two Critical hours. +24h and +168h flagged three Critical hours each.

## Bank capacity evidence

The bank alert sums all five channels and compares the result to nominal hourly capacity. An active channel with missing telemetry leaves the observed comparison unavailable. A channel known to be inactive contributes zero. At the configured warning percentage, observed volume can trigger Medium. At 100% of nominal capacity it triggers Critical for human verification. The alert shows both observed bank utilization and the forecasted P90 percentage.

October had 3,583 complete bank-hours, of which 50 reached the configured warning percentage and 23 exceeded 80% capacity. No observed bank-hour reached 100% in the four folds. The Stage 5 tests exercise the exact 100% boundary and incomplete telemetry with fixtures. The forecast-only bank metrics use the 23 October hours above 80% as positives. At +1h, +24h, and +168h, recall was 100% and precision was 10.13%, 8.13%, and 7.21%, respectively.

- Per-month and pooled forecast results [forecast_metrics.csv](forecast_metrics.csv)
- Tuned alarm results by month and horizon [alarm_metrics.csv](alarm_metrics.csv)
- Original, threshold-only, prior tuned, and revised comparisons with confusion counts [alarm_comparison.csv](alarm_comparison.csv)
- Forecast-only bank capacity metrics and observed threshold counts [bank_capacity_metrics.csv](bank_capacity_metrics.csv)
- Thresholds and replay identifier [selected_policy.json](selected_policy.json)
- Annotated spike with observed counts, predicted quantiles, residual scores, and severities [labelled_spike.csv](labelled_spike.csv)
