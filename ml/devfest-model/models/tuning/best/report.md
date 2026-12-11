# Tuning results

Evaluated 321 configurations across the three horizons. Forecast selection minimized mean WQL on March, June and September. Detector settings maximized validation recall at up to 5% FAR on each selection fold. The October metrics below were computed after selection.

## October forecasting metrics

| Hours | Model | MAE (tx/h) | RMSE (tx/h) | WAPE | MASE | WQL | P10–P90 coverage | R² |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Released ensemble | 160.107 | 311.249 | 17.82% | 0.62 | 0.088 | 80.04% | 0.918 |
| 1 | Tuned ensemble | 160.334 | 311.648 | 17.85% | 0.62 | 0.088 | 80.07% | 0.918 |
| 24 | Released ensemble | 164.064 | 318.653 | 18.26% | 0.634 | 0.092 | 80.47% | 0.915 |
| 24 | Tuned ensemble | 163.926 | 318.418 | 18.25% | 0.634 | 0.092 | 80.54% | 0.915 |
| 168 | Released ensemble | 166.321 | 324.208 | 18.51% | 0.642 | 0.093 | 81.37% | 0.912 |
| 168 | Tuned ensemble | 167.04 | 323.886 | 18.59% | 0.645 | 0.094 | 80.94% | 0.912 |

MAE and RMSE are in transactions per hour. MASE uses the fold-training 168-hour seasonal error. The P10–P90 interval uses the September conformity scores for October. Detailed results include bias, interval width, P99 coverage and all four folds.

## October detection metrics

| Task | Hours | Method | Precision | Recall | F1 | PR-AUC | ROC-AUC | FAR | Positives |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Volume peak | 1 | Released 35% surge rule | 52.75% | 11.64% | 0.191 | 0.287 | 0.692 | 1.67% | 2139 |
| Volume peak | 1 | Tuned peak detector | 65.60% | 22.11% | 0.331 | 0.431 | 0.766 | 1.86% | 2139 |
| Bank capacity | 1 | Released capacity policy | 10.13% | 100.00% | 0.184 | 0.383 | 0.993 | 5.73% | 23 |
| Bank capacity | 1 | Tuned capacity benchmark | 20.37% | 95.65% | 0.336 | 0.548 | 0.994 | 2.42% | 23 |
| Volume peak | 24 | Released 35% surge rule | 50.76% | 7.82% | 0.136 | 0.276 | 0.681 | 1.22% | 2147 |
| Volume peak | 24 | Tuned peak detector | 58.57% | 22.45% | 0.325 | 0.403 | 0.721 | 2.56% | 2147 |
| Bank capacity | 24 | Released capacity policy | 8.75% | 100.00% | 0.161 | 0.615 | 0.996 | 6.74% | 23 |
| Bank capacity | 24 | Tuned capacity benchmark | 21.78% | 95.65% | 0.355 | 0.651 | 0.995 | 2.22% | 23 |
| Volume peak | 168 | Released 35% surge rule | 56.59% | 8.15% | 0.142 | 0.274 | 0.663 | 1.01% | 2160 |
| Volume peak | 168 | Tuned peak detector | 57.33% | 22.27% | 0.321 | 0.394 | 0.716 | 2.69% | 2160 |
| Bank capacity | 168 | Released capacity policy | 8.13% | 100.00% | 0.15 | 0.472 | 0.994 | 7.30% | 23 |
| Bank capacity | 168 | Tuned capacity benchmark | 20.95% | 95.65% | 0.344 | 0.59 | 0.995 | 2.33% | 23 |

Volume positives are labeled event peaks and observations at or above the training series P95 during open hours. Capacity positives are complete bank-hours above 80% of nominal capacity. PR-AUC uses average precision. False-alarm rate is FP divided by FP + TN. The October rates reflect the fixed thresholds selected on earlier folds.

The CSVs include confusion counts, accuracy, balanced accuracy and specificity. The existing inference service can load the forecast bundle. The tuning notebook applies the detector settings in tuning.json. Model quality displays the tuned October benchmark alongside the released models.

## Files

- Forecast metrics [forecast_metrics.csv](forecast_metrics.csv)
- Detection metrics [classification_metrics.csv](classification_metrics.csv)
- Trial settings and validation scores [leaderboard.csv](leaderboard.csv)
- October figures [precision–recall](precision_recall.png) and [confusion matrices](confusion_matrices.png)
