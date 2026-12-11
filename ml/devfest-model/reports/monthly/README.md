# Monthly forecast and alert evaluation

Evaluated 909 forecast and alert settings across March, June and September 2026. Each evaluated month contains its first 720 target hours. February 4–21 supplies the first development window. Each later month uses the completed earlier windows for selection and the nearest completed window for conformal calibration.

## Forecast scores

| Month | Hours | MAE (tx/h) | RMSE (tx/h) | WAPE | MASE | WQL | P10–P90 coverage | R² |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| March | 1 | 181.333 | 376.978 | 20.41% | 0.734 | 0.108 | 78.39% | 0.906 |
| March | 24 | 215.031 | 469.177 | 24.20% | 0.86 | 0.128 | 78.93% | 0.855 |
| March | 168 | 277.851 | 602.791 | 31.27% | 1.091 | 0.168 | 71.73% | 0.76 |
| June | 1 | 159.588 | 310.143 | 18.26% | 0.648 | 0.091 | 82.00% | 0.916 |
| June | 24 | 173.677 | 355.15 | 19.88% | 0.694 | 0.1 | 83.50% | 0.889 |
| June | 168 | 186.273 | 373.535 | 21.32% | 0.745 | 0.11 | 90.59% | 0.878 |
| September | 1 | 176.791 | 337.591 | 17.71% | 0.702 | 0.088 | 81.21% | 0.918 |
| September | 24 | 183.405 | 346.689 | 18.37% | 0.728 | 0.093 | 80.51% | 0.914 |
| September | 168 | 192.145 | 361.6 | 19.24% | 0.76 | 0.097 | 81.01% | 0.906 |

Forecast errors use observed synthetic transactions. MASE divides the absolute forecast error by each series' mean 168-hour seasonal-naive error from the training period.

## Volume-peak detection

| Month | Hours | Precision | Recall | F1 | PR-AUC | ROC-AUC | FAR | Recall at ≤5% FAR | Positives |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| March | 1 | 62.24% | 35.79% | 0.454 | 0.584 | 0.619 | 13.94% | 24.25% | 6066 |
| March | 24 | 61.42% | 37.16% | 0.463 | 0.566 | 0.624 | 15.00% | 22.53% | 6071 |
| March | 168 | 56.96% | 34.44% | 0.429 | 0.509 | 0.587 | 16.87% | 15.50% | 6104 |
| June | 1 | 59.08% | 68.39% | 0.634 | 0.717 | 0.917 | 8.51% | 64.10% | 2373 |
| June | 24 | 85.73% | 53.73% | 0.661 | 0.796 | 0.926 | 1.60% | 67.82% | 2371 |
| June | 168 | 59.55% | 49.79% | 0.542 | 0.619 | 0.891 | 6.10% | 49.33% | 2380 |
| September | 1 | 51.97% | 86.31% | 0.649 | 0.436 | 0.75 | 29.19% | 12.20% | 4163 |
| September | 24 | 33.25% | 36.98% | 0.35 | 0.36 | 0.705 | 27.21% | 2.28% | 4167 |
| September | 168 | 29.74% | 29.62% | 0.297 | 0.33 | 0.68 | 25.90% | 1.38% | 4196 |

The detector evaluates open channel-hours. A positive is an event peak label or an observation at or above the series' training P95. PR-AUC is average precision. Recall at ≤5% FAR measures ranking quality at a diagnostic threshold calculated from the evaluated month's scores and labels.

## Bank capacity detection

| Month | Hours | Precision | Recall | F1 | PR-AUC | ROC-AUC | FAR | Recall at ≤5% FAR | Positives |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| March | 1 | 12.51% | 100.00% | 0.222 | 0.844 | 0.992 | 21.76% | 99.07% | 108 |
| March | 24 | 15.11% | 99.07% | 0.262 | 0.688 | 0.988 | 17.32% | 97.22% | 108 |
| March | 168 | 12.84% | 100.00% | 0.228 | 0.472 | 0.978 | 21.12% | 89.81% | 108 |
| June | 1 | 24.19% | 68.18% | 0.357 | 0.395 | 0.988 | 1.32% | 90.91% | 22 |
| June | 24 | 18.92% | 63.64% | 0.292 | 0.367 | 0.984 | 1.68% | 95.45% | 22 |
| June | 168 | 20.00% | 77.27% | 0.318 | 0.315 | 0.977 | 1.90% | 90.91% | 22 |
| September | 1 | 25.54% | 94.00% | 0.402 | 0.572 | 0.987 | 3.88% | 98.00% | 50 |
| September | 24 | 24.38% | 78.00% | 0.371 | 0.52 | 0.976 | 3.43% | 92.00% | 50 |
| September | 168 | 23.17% | 76.00% | 0.355 | 0.417 | 0.97 | 3.57% | 86.00% | 50 |

The positive class is a complete five-channel bank-hour above 80% of nominal capacity. The reported false-alarm rates come from the held-out months. The 5% limit was applied during threshold selection using the earlier observations.

## Files

- Model and baseline comparisons [forecast metrics](forecast_metrics.csv)
- Default and tuned rules, accuracy, specificity and TP/FP/TN/FN [alert metrics](alert_metrics.csv)
- Source windows, cutoffs and per-horizon configurations [selected settings](selected_settings.json)
- Forecast and detector trends [monthly figure](monthly_metrics.png)
