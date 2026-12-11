# Forecasting and bank test plots

Preceding calibration observations were limited to the first forecast origin of each holdout. Each plotted month spans its first 720 target hours. October model errors are measured across observed bank-and-channel hours. The bank charts evaluate summed hourly volumes across the five channels on complete hours. The shaded bounds sum the channel bounds.

## October forecast error

| Horizon | MAE (tx/h) | RMSE (tx/h) | WAPE | MASE | WQL | P10–P90 coverage |
| --- | --- | --- | --- | --- | --- | --- |
| +1h | 160.1 | 311.2 | 17.82% | 0.620 | 0.0881 | 80.04% |
| +24h | 164.1 | 318.7 | 18.26% | 0.634 | 0.0919 | 80.64% |
| +168h | 166.3 | 324.2 | 18.51% | 0.642 | 0.0933 | 81.32% |

WAPE is total absolute error divided by observed volume. MASE scales each series' forecast error by its training seasonal-naive error. Coverage is the proportion of observed volumes within the estimated P10–P90 interval.

## October alerts with the 30% channel rule

| Horizon | Precision | Recall | F1 | False-alarm rate |
| --- | --- | --- | --- | --- |
| +1h | 47.17% | 14.82% | 0.226 | 2.66% |
| +24h | 49.71% | 12.06% | 0.194 | 1.96% |
| +168h | 51.12% | 11.57% | 0.189 | 1.79% |

This evaluation uses open channel-hours. Positive labels include event peaks and observation hours at or above the series' training P95.

## Most influential forecast inputs

| Horizon | Input | Mean absolute impact (tx/h) |
| --- | --- | --- |
| +1h | same_slot_past4_median | 64.0 |
| +1h | relative_volume_at_origin | 46.4 |
| +1h | relative_volume_last6h | 34.4 |
| +1h | relative_volume_last24h | 30.5 |
| +1h | same_daytype_hour_median | 18.5 |
| +24h | same_slot_past4_median | 55.7 |
| +24h | relative_volume_last24h | 22.3 |
| +24h | weekday_cat | 21.3 |
| +24h | sin_week | 16.5 |
| +24h | monthday | 16.5 |
| +168h | same_slot_past4_median | 47.2 |
| +168h | confidence_weighted_impact | 44.1 |
| +168h | sin_year | 28.1 |
| +168h | monthday | 20.9 |
| +168h | same_daytype_hour_median | 17.7 |

The ranking uses mean absolute TreeSHAP contributions for the released ensemble's raw median head. Each horizon samples 48 open October rows per bank and channel. CatBoost and LightGBM contributions use their serving blend weights and are converted to transactions per hour at each row's seasonal scale. The external scale combines recent comparable working-hour and weekly levels. Contributions describe the model's estimates.

## Where statistical methods enter

- Stage 2 builds comparable-hour medians, rolling statistics, and Fourier seasonality from historical observations available at the forecast origin.
- Stage 3 uses seasonal naive and Fourier–Ridge regression as benchmarks. The CatBoost and LightGBM quantile models estimate P10, P50, P90 and P99.
- Stage 4 uses rolling-origin validation and conformal calibration to evaluate and adjust prediction bands.
- Stage 5 compares P50 with a historical median and uses the configured cutoff to trigger an Expected Volume Peak alert.

## Suggested forecast inputs

- Bank-specific days to and since salary or pension payment, including holiday-adjusted dates known at the forecast origin.
- Days since Ramadan started and local hours to iftar, with the date status from the calendar available at the forecast origin.
- The declared scale of a campaign, such as expected bill count, plus the observed volume from earlier comparable campaigns.

## Bank test plots

| Bank | Month | Complete hours | WAPE | MAE (tx/h) |
| --- | --- | --- | --- | --- |
| BNK_01 | March 2026 | 714 | 16.63% | 994.0 |
| BNK_01 | June 2026 | 714 | 13.96% | 826.6 |
| BNK_01 | October 2026 | 710 | 10.88% | 642.1 |
| BNK_02 | June 2026 | 720 | 11.39% | 505.3 |
| BNK_02 | September 2026 | 712 | 10.50% | 537.6 |
| BNK_02 | October 2026 | 720 | 10.68% | 502.3 |

- BNK_01 in March, June and October [forecast plot](BNK_01_forecasts.png)
- BNK_02 in June, September and October [forecast plot](BNK_02_forecasts.png)
