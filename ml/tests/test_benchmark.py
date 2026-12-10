"""Validate ML-4 boundaries, skill metrics and target restoration."""
import numpy as np
import pandas as pd
import pytest

from ml.config import CHANNELS, TEST_END, TEST_START, TRAIN_END, TUNING_END
from ml.evaluate import _bank_total_terminal, comparison, origin_batches, origins_for_period
from ml.events import EventHistory
from ml.train import prepare_training, score_volumes, to_volume


def test_terminal_replay_batches_keep_every_target_inside_test():
    origins = origins_for_period(TEST_START, TEST_END)
    assert len(origins) == 465
    assert origins[0] + pd.Timedelta(hours=1) == TEST_START
    assert origins[-1] + pd.Timedelta(hours=168) == TEST_END
    batches = list(origin_batches(origins))
    assert sum(map(len, batches)) == len(origins)
    assert set(pd.DatetimeIndex(np.concatenate(batches))) == set(origins)
    for batch in batches:
        assert (batch[1:] - batch[:-1] >= pd.Timedelta(hours=168)).all()


def test_fit_and_tune_masks_respect_cutoffs_and_known_declared_windows():
    start = pd.Timestamp("2026-03-01T00:00:00+01:00")
    series = pd.date_range(start, TUNING_END, freq="h")
    tx = pd.DataFrame({"ts": series, "bank_id": "BNK_01", "channel": "TPE",
                       "tx_count": 100.0, "train_target_ok": True})
    gap = TRAIN_END - pd.Timedelta(hours=1)
    incident = TRAIN_END - pd.Timedelta(hours=2)
    declared = TRAIN_END - pd.Timedelta(days=2)
    tx.loc[tx.ts.eq(gap), "tx_count"] = np.nan
    tx.loc[tx.ts.eq(incident), "train_target_ok"] = False
    events = EventHistory(pd.DataFrame([{
        "event_id": "DEC_TEST", "source": "declared", "bank_id": "BNK_01",
        "start": declared, "end": declared, "channels": "TPE", "status": "approuve",
        "created_at": start, "validated_at": start, "visibility": "soumis_validation",
    }]))
    banks = pd.DataFrame([{"bank_id": "BNK_01", **{f"launch_{channel.lower()}": start for channel in CHANNELS}}])
    train, tune = prepare_training(tx, banks, events, 168)
    assert train.ts.max() == TRAIN_END
    assert train.tx_count.notna().all()
    assert not train.ts.isin([gap, incident, declared]).any()
    assert tune.ts.min() == TRAIN_END + pd.Timedelta(hours=168)
    assert tune.ts.max() == TUNING_END
    assert tune.normal.notna().all()
    future = tx.iloc[[-1]].assign(ts=TUNING_END + pd.Timedelta(hours=1))
    with pytest.raises(ValueError, match="tuning cutoff"):
        prepare_training(pd.concat([tx, future]), banks, events, 168)


def test_volume_reconstruction_preserves_zero_and_null_support():
    observed = np.array([0, 120.0, 200.0])
    normal = np.array([0, 100.0, 400.0])
    np.testing.assert_allclose(to_volume(np.log1p(observed) - np.log1p(normal), normal), observed)
    assert to_volume([-2], [0]).tolist() == [0.0]
    assert np.isnan(to_volume([0], [np.nan])[0])


def test_comparison_scores_both_models_on_exactly_the_same_observed_samples():
    points = pd.DataFrame({
        "observed": [0.0, 100.0, np.nan, 500.0],
        "baseline": [10.0, 80.0, 500.0, 100.0],
        "model": [0.0, 110.0, 900.0, np.nan],
        "normal": [15.0, 100.0, 500.0, 100.0],
    })
    scores = comparison(points)
    assert scores["missing_targets"] == scores["unavailable_predictions"] == 1
    assert scores["baseline"]["n"] == scores["model"]["n"] == 2
    assert scores["baseline"]["wape"] == pytest.approx(.30)
    assert scores["model"]["wape"] == pytest.approx(.10)


def test_bank_total_scoring_requires_observations_for_all_channels():
    points = pd.DataFrame({
        "as_of": [TEST_START] * 4 + [TEST_START + pd.Timedelta(hours=1)] * 2,
        "bank_id": ["BNK_01", "BNK_01", "BNK_02", "BNK_02", "BNK_01", "BNK_01"],
        "observed": [100., 200., 50., np.nan, 100., 100.],
        "baseline": [100., 220., 50., 10., 120., 100.],
        "model": [90., 210., 60., 10., 100., np.nan],
        "normal": [100., 200., 50., 10., 100., 100.],
    })
    result = _bank_total_terminal(points)
    assert result["model"]["n"] == result["baseline"]["n"] == 1
    assert result["model"]["mae"] == 0
    assert result["baseline"]["mae"] == 20


def test_peak_confusion_distinguishes_false_alarms_from_false_positive_rate():
    result = score_volumes([130, 140, 90, 90, 90], [135, 100, 130, 90, 100], [100] * 5)
    assert (result["tp"], result["fp"], result["fn"], result["tn"]) == (1, 1, 1, 2)
    assert result["mae"] == pytest.approx(19)
    assert result["peak_recall"] == pytest.approx(.5)
    assert result["false_alarm_rate"] == pytest.approx(.5)
    assert result["fpr"] == pytest.approx(1 / 3)
    assert score_volumes([0, 0], [0, 1], [0, 0])["wape"] is None
