"""Verify the feature grid, causal history and the online/offline contract."""
import numpy as np
import pandas as pd
import pytest

from ml.config import CHANNELS, HORIZONS, KEY, NORMAL_LAGS
from ml.features import add_context, build_features, build_inference_features, feature_manifest, relative_target

START = pd.Timestamp("2026-02-01T00:00:00+01:00")


def series(bank="BNK_01", channel="TPE", *, offset=0, size=900):
    return pd.DataFrame({
        "bank_id": bank, "channel": channel, "ts": pd.date_range(START, periods=size, freq="h"),
        "tx_count": np.arange(size, dtype=float) + offset,
    })


def metadata(bank="BNK_01"):
    return pd.DataFrame([{"bank_id": bank, "bank_type": "privée", "weight_centre": .4,
                          "market_share": .15, **{f"launch_{channel.lower()}": START for channel in CHANNELS}}])


@pytest.mark.parametrize("min_lag", HORIZONS)
def test_lags_and_rolls_stay_in_the_series_and_before_the_anchor(min_lag):
    first = series()
    second = series("BNK_02", offset=20_000)
    features = build_features(pd.concat([second, first.iloc[::-1]], ignore_index=True), min_lag)
    assert not features.duplicated(KEY).any()
    assert len(features) == 2 * len(first)
    columns = [name for name in features if name.startswith("lag_")]
    assert min(int(name.removeprefix("lag_")) for name in columns) == min_lag
    for bank, offset in [("BNK_01", 0), ("BNK_02", 20_000)]:
        bank_rows = features.loc[features.bank_id.eq(bank)]
        assert bank_rows.iloc[0][columns].isna().all()
        point = bank_rows.iloc[-1]
        for name in columns:
            lag = int(name.removeprefix("lag_"))
            assert point[name] == offset + 899 - lag
        assert point.rolling_max_24 == offset + 899 - min_lag
        assert point.rolling_mean_24 == offset + 899 - min_lag - 11.5
        assert point.rolling_count_672 == 672


def test_weekly_level_counts_real_zero_and_ignores_missing():
    raw = series()
    raw.loc[899 - NORMAL_LAGS[0], "tx_count"] = 0
    raw.loc[899 - NORMAL_LAGS[1], "tx_count"] = np.nan
    raw.loc[899 - NORMAL_LAGS[2], "tx_count"] = 300
    raw.loc[899 - NORMAL_LAGS[3], "tx_count"] = 600
    point = build_features(raw, 168).iloc[-1]
    assert point.normal_obs == 3
    assert point.normal == 300
    assert point.log_normal == pytest.approx(np.log1p(300))
    assert point.last_known_missing == 0
    assert relative_target(pd.Series([0.0, 1.0, np.nan]), pd.Series([0.0, 0.0, 5.0])).iloc[:2].tolist() == [
        0.0, np.log(2),
    ]


def test_gaps_require_explicit_nan_rows_and_duplicates_are_rejected():
    rows = series(size=7)
    with pytest.raises(ValueError, match="regular hourly grid"):
        build_features(rows.drop(index=3), 1)
    with pytest.raises(ValueError, match="Duplicate"):
        build_features(pd.concat([rows, rows.iloc[[3]]], ignore_index=True), 1)
    rows.loc[3, "tx_count"] = np.nan
    features = build_features(rows, 1)
    assert pd.isna(features.lag_1.iloc[4])
    assert features.last_known_missing.iloc[4] == 1
    assert features.last_observed_age_hours.iloc[4] == 1


def test_constant_window_has_exactly_zero_variance_in_full_or_truncated_history():
    rows = series(channel="GUICHET")
    rows["tx_count"] = np.random.default_rng(7).integers(1, 200, size=len(rows)).astype(float)
    rows.loc[870:, "tx_count"] = 0
    full = build_features(rows, 1).iloc[-1]
    truncated = build_features(rows.tail(100), 1).iloc[-1]
    assert full.rolling_std_24 == truncated.rolling_std_24 == 0.0


@pytest.mark.parametrize("min_lag", HORIZONS)
def test_live_offline_parity_and_invariance_to_future_transactions(min_lag):
    rows = pd.concat([series(channel=channel, size=1000) for channel in CHANNELS], ignore_index=True)
    rows.loc[rows.index % 61 == 0, "tx_count"] = np.nan
    rows["approved_count"] = 999_999
    rows["declined_count"] = 999_999
    rows["amount_dzd"] = 999_999
    rows["lbl_maintenance"] = True
    rows["train_target_ok"] = True
    # Leave enough data for a full 168-hour trajectory and keep the largest window in scope.
    origin = START + pd.Timedelta(hours=825)
    hours = pd.date_range(origin + pd.Timedelta(hours=1), periods=min_lag, freq="h")
    events = pd.DataFrame([{
        "event_id": "CAL_SYNTH", "source": "calendar", "title": "Ramadan", "category": "Ramadan",
        "start": hours[0], "end": hours[-1], "channels": "TPE", "scope": "national",
        "created_at": origin, "status": "confirme", "visibility": "public", "impact": "moyen",
    }])
    offline = build_features(rows, min_lag)
    expected = add_context(offline.loc[offline.ts.isin(hours)].reset_index(drop=True),
                           events, metadata(), origin, min_lag)
    poisoned = rows.copy()
    poisoned.loc[poisoned.ts.gt(origin), "tx_count"] = 123_456_789
    online = build_inference_features(poisoned, events, metadata(), origin.tz_convert("UTC"), hours, min_lag)
    pd.testing.assert_frame_equal(expected, online, check_exact=False, rtol=1e-10, atol=1e-10)
    pd.testing.assert_frame_equal(
        online, build_inference_features(rows.loc[rows.ts.le(origin)], events, metadata(), origin, hours, min_lag))
    assert online.bank_id.cat.categories.tolist() == ["BNK_01", "BNK_02", "BNK_03", "BNK_04", "BNK_05"]
    assert online.event_ramadan.sum() == min_lag
    manifest = feature_manifest(online, min_lag)
    assert manifest["columns"] == [name for name in online if name not in {"ts", "normal"}]
    assert {"tx_count", "approved_count", "declined_count", "amount_dzd", "lbl_maintenance",
            "train_target_ok"}.isdisjoint(online)


def test_context_rejects_an_origin_earlier_than_the_lag_allows():
    features = build_features(series(size=10), 1).tail(1)
    with pytest.raises(ValueError, match="leads between 1 and min_lag"):
        add_context(features, pd.DataFrame(), metadata(), features.ts.iloc[0] - pd.Timedelta(hours=2), 1)


def test_context_cannot_relabel_features_from_a_shorter_bucket():
    features = build_features(series(size=48), 1).tail(1)
    with pytest.raises(ValueError, match="different min_lag"):
        add_context(features, pd.DataFrame(), metadata(), features.ts.iloc[0] - pd.Timedelta(hours=24), 24)


def test_replay_omits_channels_not_launched_at_origin():
    rows = series(size=10)
    banks = metadata()
    origin = START + pd.Timedelta(hours=3)
    for channel in CHANNELS[1:]:
        banks[f"launch_{channel.lower()}"] = origin + pd.Timedelta(hours=1)
    features = build_inference_features(rows, pd.DataFrame(), banks, origin,
                                        [origin + pd.Timedelta(hours=1)], 1)
    assert features.channel.tolist() == ["TPE"]
    assert features.lag_1.tolist() == [3.0]
