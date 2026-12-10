"""Verify the baseline forecast against small examples with known answers."""
import pandas as pd
import pytest

from ml.config import CHANNELS
from ml.predict import ForecastHistoryError, explain, forecast, seasonal_forecast

AS_OF = pd.Timestamp("2026-10-31T23:00:00+01:00")
BANK = "BNK_01"
POINT_COLUMNS = [
    "bank_id", "channel", "ts", "lead", "yhat", "lo", "hi", "baseline",
    "normal", "is_peak", "scenario_yhat",
]


def bank_row(bank_id=BANK, prefix_case="sql"):
    return {
        "bank_id": bank_id,
        **{
            f"launch_{channel.lower() if prefix_case == 'sql' else channel}": (
                "2024-01-01T00:00:00+01:00" if channel == "TPE" else "2026-11-02T00:00:00+01:00"
            )
            for channel in CHANNELS
        },
    }


def history_rows(values, bank_id=BANK, channel="TPE"):
    return pd.DataFrame([
        {"bank_id": bank_id, "channel": channel, "ts": ts, "tx_count": count}
        for ts, count in values
    ], columns=["bank_id", "channel", "ts", "tx_count"])


def lag(lead, weeks):
    return AS_OF + pd.Timedelta(hours=lead) - pd.Timedelta(weeks=weeks)


def run(history, banks=None, as_of=AS_OF, bank_ids=(BANK,)):
    if banks is None:
        banks = pd.DataFrame([bank_row()])
    return seasonal_forecast(history, pd.DataFrame(), banks, as_of, list(bank_ids))


def test_calibrated_bounds_and_estimated_event(monkeypatch):
    cells = {"1": {"TPE": {"q10": -0.2, "q90": 0.4}}}
    monkeypatch.setattr("ml.predict.load_bands", lambda origin: cells)
    history = history_rows([(lag(1, 1), 100), (AS_OF, 100)])
    banks = pd.DataFrame([bank_row()])
    target = AS_OF + pd.Timedelta(hours=1)
    events = pd.DataFrame([{
        "event_id": "CAL_TEST", "source": "calendar", "title": "Sport",
        "category": "sport", "start": target, "end": target, "scope": "national",
        "channels": "TPE", "status": "estime", "confidence": 0.7,
        "created_at": AS_OF, "updated_at": AS_OF,
    }])
    regular = run(history).iloc[0]
    wider = seasonal_forecast(history, events, banks, AS_OF, [BANK]).iloc[0]
    assert wider.yhat == regular.yhat == 100
    assert 0 <= wider.lo < regular.lo < 100 < regular.hi < wider.hi


def test_terminal_leads_level_bounds_and_peak(monkeypatch):
    monkeypatch.setattr("ml.predict.load_bands", lambda origin: None)
    history = history_rows([
        (lag(1, 1), 800), (lag(1, 2), 200), (lag(1, 3), 200), (lag(1, 4), 200),
        (lag(24, 1), 80), (AS_OF, 700),
    ])
    result = run(history)
    assert list(result.columns) == POINT_COLUMNS
    assert len(result) == 168
    assert not result.duplicated(["bank_id", "channel", "ts"]).any()
    assert result.lead.tolist() == list(range(1, 169))
    assert result.ts.tolist() == [AS_OF + pd.Timedelta(hours=lead) for lead in range(1, 169)]
    first, day, week = (result.loc[result.lead.eq(lead)].iloc[0] for lead in (1, 24, 168))
    assert (first.yhat, first.baseline, first.normal) == (800, 800, 350)
    assert (first.lo, first.hi) == pytest.approx((680, 920))
    assert first.is_peak
    assert day.yhat == 80 and week.yhat == 700
    assert not day.is_peak and not week.is_peak
    assert result.scenario_yhat.isna().all()
    assert result.to_dict("records")[0]["scenario_yhat"] is None


def test_weekly_fallback_preserves_zero_and_matches_timestamps_across_gaps(monkeypatch):
    monkeypatch.setattr("ml.predict.load_bands", lambda origin: None)
    history = history_rows([
        (lag(1, 1), 0), (lag(1, 2), 200),
        (lag(2, 1), None), (lag(2, 2), 210), (lag(2, 3), 220),
        (lag(3, 3), 320),
        (lag(4, 4), 400), (lag(4, 5), 500),
    ])
    points = run(history)
    assert points.yhat.iloc[:4].tolist() == [0, 210, 320, 450]
    assert points.normal.iloc[:4].tolist() == [100, 215, 320, 400]
    assert points.loc[0, ["lo", "hi"]].tolist() == [0, 0]
    assert not points.loc[0, "is_peak"]


def test_sparse_series_uses_adjusted_daily_then_recent_profile():
    history = history_rows([
        (pd.Timestamp("2026-09-25T00:00:00+01:00"), 100),
        (pd.Timestamp("2026-10-30T00:00:00+01:00"), 300),
        (AS_OF, 500),
    ])
    result = run(history)
    assert result.yhat.iloc[0] == pytest.approx(200 * 400 / 300)
    assert result.yhat.iloc[1] == pytest.approx(400)
    assert result.normal.iloc[:2].tolist() == pytest.approx(result.yhat.iloc[:2].tolist())


def test_replay_does_not_use_other_banks_future_observations_or_events(monkeypatch):
    monkeypatch.setattr("ml.predict._artifacts", lambda origin: (None, {}, False))
    clean = history_rows([(lag(1, 1), 300), (AS_OF, 200)])
    other_bank = history_rows([("foreign timestamp outside the requested scope", -1)], "BNK_02")
    future = history_rows([(AS_OF + pd.Timedelta(hours=1), float("inf")),
                           (AS_OF + pd.Timedelta(hours=1), 1234567)])
    history = pd.concat([clean, future, other_bank], ignore_index=True)
    before = history.copy(deep=True)
    banks = pd.DataFrame([bank_row("BNK_02"), bank_row()])
    events = pd.DataFrame([{"bank_id": "BNK_02"}, {"bank_id": BANK}])
    result = forecast(history, events, banks, AS_OF, [BANK], events)
    reference = forecast(clean, pd.DataFrame(), banks, AS_OF, [BANK])
    pd.testing.assert_frame_equal(reference, result)
    pd.testing.assert_frame_equal(history, before)
    assert explain(history, events, banks, AS_OF, [BANK], events) == []


def test_optimized_forecast_scope_scenario_and_counterfactual(monkeypatch):
    class TestBooster:
        def feature_name(self):
            return ["bank_id", "channel", "normal"]

        def predict(self, features, num_threads):
            assert features.bank_id.eq(BANK).all() and features.channel.eq("TPE").all()
            return [0.0] * len(features)

    table = {"trained_through": "2026-04-30T23:00:00+01:00",
             "by_type": {"billetterie_en_ligne": {"factor": 1.5, "q25": 1.3, "q75": 1.7, "n_events": 4}},
             "by_impact": {}}
    monkeypatch.setattr("ml.predict._artifacts", lambda origin: (table, {1: TestBooster()}, True))
    banks = pd.DataFrame([bank_row(), bank_row("BNK_02")])
    history = history_rows([(lag(1, 1), 100), (lag(1, 2), 140), (AS_OF, 120)])
    target = AS_OF + pd.Timedelta(hours=1)
    approved = {"event_id": "DEC_TICKET", "source": "declared", "bank_id": BANK, "category": "billetterie en ligne",
                "title": "Billetterie", "channels": "TPE", "impact": "eleve", "status": "approuve",
                "start": target, "end": target, "created_at": AS_OF, "updated_at": AS_OF, "validated_at": AS_OF}
    plain = forecast(history, pd.DataFrame(), banks, AS_OF, [BANK])
    official = forecast(history, pd.DataFrame([approved]), banks, AS_OF, [BANK])
    pending = {**approved, "status": "en_attente", "validated_at": None}
    foreign = {**pending, "event_id": "DEC_OTHER_BANK", "bank_id": "BNK_02"}
    scenario = forecast(history, pd.DataFrame([pending]), banks, AS_OF, [BANK], pd.DataFrame([pending, foreign]))
    assert official.attrs["optimized_points"] == 1
    assert plain.iloc[0].baseline == pytest.approx(100)
    assert plain.iloc[0].yhat == pytest.approx(120)
    assert official.iloc[0].yhat == pytest.approx(180)
    assert scenario.iloc[0].yhat == pytest.approx(120)
    assert scenario.iloc[0].scenario_yhat == pytest.approx(180)
    assert scenario.iloc[1].scenario_yhat == pytest.approx(scenario.iloc[1].yhat)
    assert (official.lo.le(official.yhat) & official.hi.ge(official.yhat)).all()
    result, = explain(history, pd.DataFrame([pending]), banks, AS_OF, [BANK], pd.DataFrame([pending, foreign]))
    assert result["event_id"] == "DEC_TICKET"
    assert (result["effect_pct"], result["effect_lo_pct"], result["effect_hi_pct"]) == pytest.approx((50, 30, 70))


def test_calendar_scenario_does_not_activate_proposal_in_official_curve(monkeypatch):
    class CalendarBooster:
        def feature_name(self):
            return ["event_sport"]

        def predict(self, features, num_threads):
            return (features.event_sport * 0.3).to_numpy()

    monkeypatch.setattr("ml.predict._artifacts", lambda origin: (None, {1: CalendarBooster()}, True))
    history = history_rows([(lag(1, 1), 100), (AS_OF, 100)])
    banks = pd.DataFrame([bank_row()])
    target = AS_OF + pd.Timedelta(hours=1)
    proposed = pd.DataFrame([{"event_id": "CAL_PROPOSED", "source": "calendar", "bank_id": None,
                             "category": "sport", "title": "Sport", "scope": "national", "channels": "TPE",
                             "status": "propose", "confidence": 0.8, "start": target, "end": target,
                             "created_at": AS_OF, "updated_at": AS_OF}])
    official = forecast(history, proposed, banks, AS_OF, [BANK])
    scenario = forecast(history, proposed, banks, AS_OF, [BANK], proposed)
    pd.testing.assert_series_equal(official.yhat, scenario.yhat)
    assert scenario.iloc[0].scenario_yhat > scenario.iloc[0].yhat
    assert scenario.iloc[1].scenario_yhat == scenario.iloc[1].yhat
    result, = explain(history, proposed, banks, AS_OF, [BANK], proposed)
    assert result["event_id"] == "CAL_PROPOSED" and result["effect_pct"] > 0


def test_accepts_sql_strings_raw_launch_columns_and_aware_replay_origin():
    history = history_rows([(lag(1, 1).isoformat(), 300), (AS_OF.isoformat(), 200)])
    result = run(history, pd.DataFrame([bank_row(prefix_case="raw")]), AS_OF.tz_convert("UTC"))
    assert result.ts.iloc[0].isoformat() == "2026-11-01T00:00:00+01:00"
    assert result.yhat.iloc[0] == 300
    # GAB and the other channels launch within the horizon. They have no history at as_of.
    assert set(result.channel) == {"TPE"}


def test_no_forecast_when_all_requested_channels_are_unlaunched():
    bank = bank_row()
    bank["launch_tpe"] = "2026-11-02T00:00:00+01:00"
    unlaunched = run(history_rows([]), pd.DataFrame([bank]))
    empty_scope = run(history_rows([]), bank_ids=())
    assert unlaunched.empty
    assert list(unlaunched.columns) == POINT_COLUMNS
    pd.testing.assert_frame_equal(unlaunched, empty_scope)


def test_missing_history_for_an_active_series_is_explicit():
    bank = bank_row()
    bank["launch_tpe"] = "2026-10-31T23:00:00+01:00"
    history = history_rows([(lag(1, 1), 100), (AS_OF, None)])
    with pytest.raises(ForecastHistoryError, match="BNK_01/TPE"):
        run(history, pd.DataFrame([bank]))


@pytest.mark.parametrize("invalid_origin", ["2026-10-31T23:00:00", "2026-10-31T23:30:00+01:00"])
def test_rejects_invalid_origin(invalid_origin):
    with pytest.raises(ValueError, match="as_of"):
        run(history_rows([]), as_of=invalid_origin)


def test_rejects_history_without_an_explicit_offset():
    with pytest.raises(ValueError, match="history.ts"):
        run(history_rows([("2026-10-31T23:00:00", 100)]))


def test_rejects_duplicate_causal_history():
    history = history_rows([(AS_OF, 100), (AS_OF, 200)])
    with pytest.raises(ValueError, match="Duplicate hourly history"):
        run(history)


def test_rejects_incomplete_bank_metadata():
    with pytest.raises(ValueError, match="each requested bank_id"):
        run(history_rows([]), bank_ids=(BANK, "BNK_02"))
