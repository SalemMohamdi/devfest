# Transaction Forecast

The notebooks run in order. They read the seven supplied synthetic CSVs, retain missing telemetry as null, and write 150 DPI PNG diagnostics to `plots/stage_<n>/`.

| Stage | Branch | Deliverable and verification |
| --- | --- | --- |
| 1 | `dev-etl` | Raw ingestion, 401,400-row canonical panel, data integrity and RLS tests |
| 2 | `dev-etl` | Point-in-time event versions, horizon-safe features and comparable weekday/hour in previous months |
| 3 | `exp-catboost` | Seasonal naive and Fourier-Ridge benchmarks, CatBoost MultiQuantile and LightGBM experiments |
| 4 | `exp-catboost` | Four chronological holdouts, peak and outage slices, out-of-fold CQR calibration |
| 5 | `prod-nov2026` | Configurable volume, capacity and deviation rules, historical alert diagnostics |
| 6 | `prod-nov2026` | Final artifacts, November forecasts, scenario inference and promotion to `main` |
| 7 | `main` | Streamlit workflow, Gemini drafts and read-only Q&A, role and end-to-end verification |

The November actuals are held by the jury. The production run uses calendar availability at each simulated origin and caps observed lags at the end of October. A human can approve and replay a November scenario using the frozen telemetry and updated event inputs. Forecasts and event effects are statistical estimates. Only bank-level comparisons with nominal capacity use capacity risk terminology.
