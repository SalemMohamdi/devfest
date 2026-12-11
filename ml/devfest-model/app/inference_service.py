"""Scenario inference using saved November inputs and RLS-scoped events."""

import json
from time import perf_counter
from uuid import uuid4

import pandas as pd

from app.alerts import alert_log
from app.db import ROOT, copy_frame, read_frame
from app.events import read_event_timeline
from app.features import HORIZONS, NOVEMBER, attach_events
from app.model_runtime import ForecastModel, KEY, Q_COLUMNS

FORECAST_FIELDS = [
    "forecast_run_id", "run_kind", "forecast_origin", "horizon_hours", *KEY, *Q_COLUMNS,
    "approved_p50", "declined_p50", "amount_dzd_p50", "baseline_naive_tx", "reference_tx",
    "top_event_driver", "active_event", "estimated_event_uplift_pct", "uplift_p10_pct", "uplift_p90_pct",
]


class InferenceService:
    def __init__(self, folder=ROOT / "models/final"):
        self.static = {h: pd.read_parquet(folder / f"static_h{h}.parquet") for h in HORIZONS}
        offsets = json.loads((folder / "calibration.json").read_text(encoding="utf-8"))
        self.models = {
            h: ForecastModel(folder / f"h{h}", {
                (row["bank_id"], row["channel"]): (row["interval_offset"], row["upper_tail_offset"])
                for row in offsets if row["horizon_hours"] == h
            }) for h in HORIZONS
        }

    def calculate(self, conn, account, *, start, end, bank_id=None, pending=(), horizons=HORIZONS, explain=True):
        start = max(pd.Timestamp(start).ceil("h"), NOVEMBER[0])
        end = min(pd.Timestamp(end).floor("h"), NOVEMBER[-1])
        if start > end:
            return pd.DataFrame()
        if account.bank_id is not None and bank_id not in (None, account.bank_id):
            raise PermissionError("That bank is outside the active account scope.")
        bank_id = account.bank_id or bank_id
        banks = read_frame(conn, "SELECT * FROM raw_banks ORDER BY bank_id")
        timeline = read_event_timeline(conn, banks)
        overrides = tuple(eid for eid, changes in timeline.actions.items()
                          if any(action["audit_id"].startswith("AUD_LIVE_") for action in changes))
        result = []
        for h in horizons:
            base = self.static[h]
            eligible = base.timestamp_hour.between(start, end)
            if bank_id is not None:
                eligible &= base.bank_id.eq(bank_id)
            scenario = attach_events(base.loc[eligible], timeline, pending=pending, overrides=overrides)
            result.append(self.models[h].serving_result(scenario, explain=explain))
        return pd.concat(result, ignore_index=True)

    def refresh_event(self, conn, account, event, previous=None):
        start_at = perf_counter()
        private = event["visibility"] == "organisation_uniquement"
        bank = event["bank_id"] if private or account.bank_id is not None else None
        intervals = (event, previous) if previous else (event,)
        start = min(row["start_datetime"] for row in intervals)
        end = max(row["end_datetime"] for row in intervals)
        forecasts = self.calculate(conn, account, start=start, end=end, bank_id=bank)
        if forecasts.empty:
            return {"forecasts": 0, "alerts": 0, "seconds": perf_counter() - start_at, "run_id": None}
        run = uuid4()
        rules = read_frame(conn, "SELECT * FROM alert_rules")
        banks = read_frame(conn, "SELECT * FROM raw_banks")
        alerts = alert_log(forecasts, rules, banks, run, "scenario")
        write_predictions(conn, forecasts, run, "scenario")
        alert_count = copy_frame(conn, "alerts_log", alerts, conflict="ON CONFLICT DO NOTHING")
        return {"forecasts": len(forecasts), "alerts": alert_count, "seconds": perf_counter() - start_at,
                "run_id": run, "estimates": forecasts}


def write_predictions(conn, forecast, run_id, kind):
    output = forecast.assign(forecast_run_id=str(run_id), run_kind=kind)
    return copy_frame(conn, "forecasts_hourly", output[FORECAST_FIELDS], conflict="ON CONFLICT DO NOTHING")
