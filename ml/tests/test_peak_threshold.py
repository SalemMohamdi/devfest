"""ML-11: calibrated peak trigger. The definition of a REAL peak stays +30 %; only the forecast level that
announces it is calibrated, on June only, and it never goes below +10 %."""
import json

import pandas as pd
import pytest

from ml import peak_threshold as pt
from ml import predict
from ml.bands import band_metadata
from ml.config import PEAK_PCT, PEAK_THRESHOLD_FILE, TEST_START, VALID_END
from ml.selection import json_fingerprint


def test_real_peak_definition_does_not_move_with_the_trigger():
    # observed +20 % is not a real peak, even when a +10 % trigger announces it
    row = pt.scores([1200.0], [1150.0], [1000.0], 0.10)
    assert row["real_peaks"] == 0 and row["fp"] == 1 and row["recall"] is None
    hit = pt.scores([1400.0], [1150.0], [1000.0], 0.10)
    assert hit["tp"] == 1 and hit["precision"] == 1.0
    assert pt.scores([1400.0], [1150.0], [1000.0], PEAK_PCT)["fn"] == 1


def test_small_volumes_are_never_peaks():
    assert pt.scores([90.0], [90.0], [50.0], 0.10)["announced"] == 0


def test_choose_keeps_the_precision_floor_and_prefers_fewer_alerts_on_ties():
    grid = {0.30: {"precision": 0.6, "f1": 0.2}, 0.20: {"precision": 0.5, "f1": 0.4},
            0.10: {"precision": 0.3, "f1": 0.5}}  # best F1 but under the floor
    assert pt.choose(grid) == 0.20
    tie = {0.30: {"precision": 0.6, "f1": 0.4}, 0.20: {"precision": 0.5, "f1": 0.4}}
    assert pt.choose(tie) == 0.30
    assert pt.choose({0.10: {"precision": 0.2, "f1": 0.5}, 0.30: {"precision": None, "f1": None}}) == PEAK_PCT


def test_grid_never_goes_below_ten_percent():
    assert min(pt.GRID) == 0.10 and max(pt.GRID) == PEAK_PCT


@pytest.mark.skipif(not PEAK_THRESHOLD_FILE.exists(), reason="run python -m ml.peak_threshold")
def test_committed_calibration_uses_june_only_and_beats_the_plus30_rule():
    data = json.loads(PEAK_THRESHOLD_FILE.read_text(encoding="utf-8"))
    assert pd.Timestamp(data["calibration_period"][1]) == VALID_END < TEST_START
    assert data["quantiles_sha256"] == json_fingerprint(band_metadata())
    for h, trigger in data["triggers"].items():
        assert 0.10 <= trigger <= PEAK_PCT
        test = data["test"][h]
        assert test["model_calibrated"]["f1"] > test["model_plus30"]["f1"]
        assert test["model_calibrated"]["recall"] > test["model_plus30"]["recall"]
        assert test["model_calibrated"]["precision"] > test["baseline_plus30"]["precision"]


@pytest.mark.skipif(not PEAK_THRESHOLD_FILE.exists(), reason="run python -m ml.peak_threshold")
def test_margins_apply_only_where_lightgbm_serves():
    served = predict.peak_margins(pd.Timestamp("2026-10-31T23:00:00+01:00"))
    assert len(served) == 168 and all(0 < m < 1 for m in served)
    triggers = predict.peak_triggers()
    assert served[0] == pytest.approx((1 + triggers[1]) / (1 + PEAK_PCT))
    assert served[167] == pytest.approx((1 + triggers[168]) / (1 + PEAK_PCT))
    # before the June calibration the baseline is served: plain +30 % rule
    assert predict.peak_margins(pd.Timestamp("2026-05-10T23:00:00+01:00")) == [1.0] * 168


def test_missing_or_stale_file_falls_back_to_plus30(monkeypatch, tmp_path):
    monkeypatch.setattr(predict, "PEAK_THRESHOLD_FILE", tmp_path / "absent.json")
    assert predict.peak_triggers() == {}
    stale = tmp_path / "stale.json"
    stale.write_text(json.dumps({"quantiles_sha256": "other bands", "triggers": {"1": 0.1}}), encoding="utf-8")
    monkeypatch.setattr(predict, "PEAK_THRESHOLD_FILE", stale)
    assert predict.peak_triggers() == {}
    assert predict.peak_margins(pd.Timestamp("2026-10-31T23:00:00+01:00")) == [1.0] * 168
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"quantiles_sha256": json_fingerprint(band_metadata()),
                               "triggers": {"1": 0.5, "24": -1, "168": 0.1}}), encoding="utf-8")
    monkeypatch.setattr(predict, "PEAK_THRESHOLD_FILE", bad)
    assert predict.peak_triggers() == {168: 0.1}  # out-of-range values are ignored
