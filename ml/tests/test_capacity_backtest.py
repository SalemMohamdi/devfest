import pandas as pd
import pytest

from ml.capacity_backtest import capacity_scores, choose_margin, total_banks
from ml.config import CHANNELS


def test_capacity_margin_catches_calibration_crossings_at_the_boundary():
    rows = pd.DataFrame({
        "forecast": [76.0, 68.0, 70.0, 30.0],
        "observed": [87.0, 85.0, 71.0, 32.0],
        "capacity": [100.0] * 4,
    })

    margin, n_crossings = choose_margin(rows)
    original = capacity_scores(rows, "forecast")
    guarded = capacity_scores(rows, "forecast", margin)

    assert margin == pytest.approx(0.17)
    assert n_crossings == original["fn"] == guarded["tp"] == 2
    assert guarded["fn"] == 0
    assert guarded["fp"] == 1
    assert capacity_scores(rows, "forecast", margin, truth_threshold=1.0)["recall"] is None


def test_incomplete_observed_bank_total_does_not_count_as_a_negative():
    points = pd.DataFrame({
        "ts": [pd.Timestamp("2026-07-14T08:00:00+01:00")] * 5,
        "as_of": [pd.Timestamp("2026-07-14T07:00:00+01:00")] * 5,
        "bank_id": ["BNK_01"] * 5,
        "channel": CHANNELS,
        "observed": [20, 20, 20, 20, None],
        "previous": [16] * 5,
        "forecast": [18] * 5,
    })
    banks = pd.DataFrame({"bank_id": ["BNK_01"], "capacity_tx_per_hour": [100]})
    totals = total_banks(points, banks)
    assert totals.forecast.iloc[0] == 90
    assert totals.observed.isna().all()
    assert capacity_scores(totals, "forecast")["n"] == 0
