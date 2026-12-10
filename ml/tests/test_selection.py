import json

import pandas as pd
import pytest

from ml import predict, selection


@pytest.mark.parametrize(("baseline", "model", "expected"), [
    (0.3, 0.2, "lightgbm"),
    (0.3, 0.3, "baseline"),
    (0.3, 0.4, "baseline"),
    (None, 0.2, "baseline"),
    (0.3, float("nan"), "baseline"),
])
def test_lightgbm_requires_a_finite_strict_win(baseline, model, expected):
    assert selection.select_engine(baseline, model) == expected


def test_selection_loads_only_winning_horizon_and_rejects_stale_bands(monkeypatch, tmp_path):
    version = {"calibrated_through": "2026-06-30T23:00:00+01:00", "uplift_sha256": "uptodate",
               "optimized_model_sha256": {str(h): f"verified{h}" for h in (1, 24, 168)}}
    manifest = {
        "serving_selection": {"quantiles_sha256": selection.json_fingerprint(version)},
        "horizons": [
            {"horizon": f"{h}h", "selected": selected, "baseline": {"wape": .2}, "model": {"wape": wape}}
            for h, selected, wape in ((1, "baseline", .25), (24, "lightgbm", .19), (168, "lightgbm", .2))
        ],
    }
    metrics = tmp_path / "metrics.json"
    metrics.write_text(json.dumps(manifest), encoding="utf-8")
    uplift = tmp_path / "uplift.json"
    uplift.touch()
    for h in (1, 24, 168):
        (tmp_path / f"model_h{h}.txt").touch()
    monkeypatch.setattr(selection, "METRICS_FILE", metrics)
    monkeypatch.setattr(predict, "UPLIFT_FILE", uplift)
    monkeypatch.setattr(predict, "MODEL_DIRECTORY", tmp_path)
    monkeypatch.setattr(predict, "_read_uplift", lambda *_: ({"sample": True}, "uptodate"))
    monkeypatch.setattr(predict, "band_metadata", lambda: version)
    monkeypatch.setattr(predict, "_load_booster", lambda path, stamp, expected: (path.name, expected))
    assert selection.selected_horizons("old version") == set()
    assert predict._artifacts(pd.Timestamp("2026-10-31T23:00:00+01:00"))[1] == {24: ("model_h24.txt", "verified24")}


def test_release_uses_packaged_booster_only_from_training_cutoff(monkeypatch, tmp_path):
    cutoff = pd.Timestamp("2026-10-31T23:00:00+01:00")
    final_uplift = {"trained_through": cutoff.isoformat(), "n_events": 39}
    historical = {"trained_through": "2026-04-30T23:00:00+01:00", "n_events": 27}
    historical_hash = selection.json_fingerprint(historical)
    bands = {"calibrated_through": "2026-06-30T23:00:00+01:00", "uplift_sha256": historical_hash}
    release = {"trained_through": cutoff.isoformat(), "quantiles_sha256": selection.json_fingerprint(bands),
               "uplift_sha256": selection.json_fingerprint(final_uplift), "models": {"1": {"sha256": "final_h1"}}}
    path = tmp_path / "uplift.json"
    path.touch()
    (tmp_path / "model_h1.txt").touch()
    monkeypatch.setattr(predict, "UPLIFT_FILE", path)
    monkeypatch.setattr(predict, "ARTIFACTS", tmp_path)
    monkeypatch.setattr(predict, "MODEL_DIRECTORY", tmp_path / "absent-experiments")
    monkeypatch.setattr(predict, "selected_horizons", lambda _: {1})
    monkeypatch.setattr(predict, "serving_metrics", lambda _: {"release": release})
    monkeypatch.setattr(predict, "band_metadata", lambda: bands)
    monkeypatch.setattr(predict, "_read_uplift", lambda *_: ({**historical, "release": final_uplift}, historical_hash))
    monkeypatch.setattr(predict, "_load_booster", lambda file, stamp, expected: (file.name, expected))
    before, old_models, _ = predict._artifacts(cutoff - pd.Timedelta(hours=1))
    after, new_models, _ = predict._artifacts(cutoff)
    assert before["n_events"] == 27 and not old_models
    assert after == final_uplift and new_models == {1: ("model_h1.txt", "final_h1")}


def _replay_setup(monkeypatch, tmp_path, policy=frozenset({1, 24, 168})):
    """Artifacts folder with only the committed replay copy (no experiment folder, as in a fresh clone)."""
    bands = {"calibrated_through": "2026-06-30T23:00:00+01:00", "uplift_sha256": "uptodate",
             "optimized_model_sha256": {str(h): f"replay{h}" for h in (1, 24, 168)}}
    replay = tmp_path / predict.REPLAY_SUBDIR
    replay.mkdir()
    for h in (1, 24, 168):
        (replay / f"model_h{h}.txt").touch()
    release = {"trained_through": "2026-10-31T23:00:00+01:00", "quantiles_sha256": selection.json_fingerprint(bands),
               "uplift_sha256": selection.json_fingerprint({"n_events": 39}),
               "models": {str(h): {"sha256": f"final{h}"} for h in (1, 24, 168)}}
    for h in (1, 24, 168):
        (tmp_path / f"model_h{h}.txt").touch()
    uplift = tmp_path / "uplift.json"
    uplift.touch()
    monkeypatch.setattr(predict, "UPLIFT_FILE", uplift)
    monkeypatch.setattr(predict, "ARTIFACTS", tmp_path)
    monkeypatch.setattr(predict, "MODEL_DIRECTORY", tmp_path / "absent-experiments")
    monkeypatch.setattr(predict, "selected_horizons", lambda _: set(policy))
    monkeypatch.setattr(predict, "serving_metrics", lambda _: {"release": release})
    monkeypatch.setattr(predict, "band_metadata", lambda: bands)
    monkeypatch.setattr(predict, "_read_uplift", lambda *_: ({"n_events": 27, "release": {"n_events": 39}}, "uptodate"))
    # A fake booster = (folder name, file name, checksum) so the test sees where it was loaded from.
    monkeypatch.setattr(predict, "_load_booster", lambda file, stamp, expected: (file.parent.name, file.name, expected))
    return replay


def test_replay_before_cutoff_loads_committed_replay_boosters_without_experiment_folder(monkeypatch, tmp_path):
    _replay_setup(monkeypatch, tmp_path)
    _, models, calibrated = predict._artifacts(pd.Timestamp("2026-10-17T23:00:00+01:00"))
    assert calibrated
    assert models == {h: (predict.REPLAY_SUBDIR, f"model_h{h}.txt", f"replay{h}") for h in (1, 24, 168)}


def test_model_label_names_the_engine_really_served(monkeypatch, tmp_path):
    replay = _replay_setup(monkeypatch, tmp_path)
    assert predict.model_label("2026-10-31T23:00:00+01:00") == predict.MODEL_VERSION
    assert predict.model_label("2026-10-17T23:00:00+01:00") == predict.REPLAY_LABEL
    # Before the June calibration no booster may be used: the label must say baseline.
    assert predict.model_label("2026-05-10T12:00:00+01:00") == predict.BASELINE_LABEL
    # A replay booster missing on disk -> the label lists only the horizons really loaded.
    (replay / "model_h168.txt").unlink()
    assert predict.model_label("2026-10-17T23:00:00+01:00") == predict.REPLAY_LABEL + "_h1_h24"
    for h in (1, 24):
        (replay / f"model_h{h}.txt").unlink()
    assert predict.model_label("2026-10-17T23:00:00+01:00") == predict.BASELINE_LABEL


def test_labels_fit_the_run_table_column():
    longest = max(len(predict.MODEL_VERSION), len(predict.REPLAY_LABEL)) + len("_h24_h168")
    assert longest <= 40 and len(predict.BASELINE_LABEL) <= 40


def test_committed_replay_boosters_match_the_calibrated_checksums():
    """The files in ml/artifacts/replay/ are the exact boosters the June bands and ML-8 scores were measured on."""
    from ml.bands import band_metadata
    from ml.clean import sha256
    expected = band_metadata()["optimized_model_sha256"]
    folder = predict.ARTIFACTS / predict.REPLAY_SUBDIR
    assert {h: sha256(folder / f"model_h{h}.txt") for h in expected} == expected
