"""CatBoost ensemble: the team's second forecast model (CatBoost + LightGBM quantiles + calibration).

Switch with FORECAST_MODEL=catboost in .env (lightgbm = M1's model in ml/, baseline = seasonal naive).
Entry point: ml_catboost.model.forecast. Files: ml_catboost/artifacts/. No database, no PostgreSQL.
"""
