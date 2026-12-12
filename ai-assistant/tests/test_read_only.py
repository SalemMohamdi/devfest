import unittest

from forecast_assistant import (
    explain_alert,
    explain_forecast_hour,
    find_event_overlaps,
    forecast_watchlist,
    summarize_alerts,
)
from forecast_assistant.alerts import AlertSnapshot
from forecast_assistant.events import VisibleEvent
from forecast_assistant.forecasts import ForecastSnapshot
from forecast_assistant.watchlist import VolumeRule

BANK = "BNK_01"
CHANNEL = "ECOMMERCE"
AS_OF = "2026-11-05T23:00:00+01:00"
FORECAST_AS_OF = "2026-10-31T23:00:00+01:00"
START = "2026-11-06T10:00:00+01:00"
END = "2026-11-06T22:00:00+01:00"


class ReadOnlyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.alert: AlertSnapshot = {
            "alert_id": "ALR_0006",
            "run_id": "RUN_0042",
            "bank_id": BANK,
            "channel": CHANNEL,
            "start": START,
            "end": END,
            "priority": "moyenne",
            "horizon": "168h",
            "status": "nouvelle",
            "reason": "Prévision max 1 983 tx/h, +35.4 % vs niveau habituel ; lié à : DEC_0051 Billetterie (approuvé)",
            "suggested_action": "Vérifier la supervision de la passerelle e-commerce et l’astreinte",
            "linked_event_ids": ["DEC_0051"],
        }
        self.event: VisibleEvent = {
            "event_id": "DEC_0051",
            "title": "Billetterie en ligne",
            "bank_id": BANK,
            "source": "declared",
            "status": "approuve",
            "start": START,
            "end": END,
            "channels": [CHANNEL, "MOBILE"],
        }
        self.forecast: ForecastSnapshot = {
            "run_id": "RUN_0042",
            "bank_id": BANK,
            "channel": CHANNEL,
            "as_of": FORECAST_AS_OF,
            "points": [
                {"ts": START, "yhat": 1983.4, "lo": 1650, "hi": 2200, "normal": 1465, "is_peak": True},
            ],
            "explanations": [{
                "event_id": "DEC_0051",
                "bank_id": BANK,
                "status": "approuve",
                "effect_pct": 51.2,
                "effect_lo_pct": 43.4,
                "effect_hi_pct": 75.7,
            }],
        }
        self.rule: VolumeRule = {"pct_increase": 30, "min_volume": 100, "abs_threshold": None}

    def test_alert_traces_the_reason_and_the_distinct_event_effect(self) -> None:
        result = explain_alert(self.alert, authorized_bank_id=BANK, visible_events=[self.event], forecast=self.forecast)

        self.assertEqual(result["status"], "ok")
        self.assertIn("+35,4 % par rapport au niveau habituel", result["answer"])
        self.assertIn("Priorité moyenne et horizon +7 jours", result["answer"])
        self.assertIn("Billetterie en ligne", result["answer"])
        self.assertIn("+51,2 % sur les heures et canaux de cet événement", result["answer"])
        self.assertIn("de +43,4 % à +75,7 %", result["answer"])
        self.assertIn(self.alert["suggested_action"], result["answer"])
        self.assertEqual([(item["type"], item["id"]) for item in result["sources"]], [
            ("alert", "ALR_0006"), ("event", "DEC_0051"), ("forecast", "RUN_0042"),
        ])

    def test_alert_requires_effects_from_the_same_run_and_bank(self) -> None:
        effect = self.forecast["explanations"][0]
        variants = [
            {**self.forecast, "run_id": "RUN_0043"},
            {**self.forecast, "bank_id": "ALL"},
            {**self.forecast, "explanations": [{**effect, "bank_id": "BNK_02"}]},
            {**self.forecast, "explanations": [{**effect, "status": "en_attente"}]},
        ]
        for forecast in variants:
            with self.subTest(forecast=forecast):
                result = explain_alert(
                    self.alert, authorized_bank_id=BANK, visible_events=[self.event], forecast=forecast,
                )
                self.assertIn("Billetterie en ligne", result["answer"])
                self.assertNotIn("51,2", result["answer"])
                self.assertEqual([item["type"] for item in result["sources"]], ["alert", "event"])

    def test_a_saved_single_bank_effect_can_inherit_its_forecast_scope(self) -> None:
        del self.forecast["explanations"][0]["bank_id"]

        result = explain_alert(self.alert, authorized_bank_id=BANK, visible_events=[self.event], forecast=self.forecast)

        self.assertIn("+51,2 %", result["answer"])
        self.assertEqual(result["sources"][-1]["id"], "RUN_0042")

    def test_alert_omits_linked_records_outside_scope_even_in_the_saved_reason(self) -> None:
        self.alert["reason"] += ", DEC_0060 Nom confidentiel (approuvé)"
        self.alert["linked_event_ids"].append("DEC_0060")
        other_bank = {**self.event, "event_id": "DEC_0060", "bank_id": "BNK_02", "title": "Nom confidentiel"}

        result = explain_alert(self.alert, authorized_bank_id=BANK, visible_events=[other_bank], forecast=self.forecast)

        self.assertNotIn("confidentiel", result["answer"])
        self.assertNotIn("DEC_0051", result["answer"])
        self.assertEqual([item["id"] for item in result["sources"]], ["ALR_0006"])

    def test_alert_from_another_bank_has_the_same_reply_as_a_missing_alert(self) -> None:
        result = explain_alert(self.alert, authorized_bank_id="BNK_02", visible_events=[self.event])
        self.assertEqual(result, explain_alert(None, authorized_bank_id="BNK_02"))

    def test_archived_alert_keeps_its_status_in_the_explanation(self) -> None:
        self.alert["status"] = "remplacee"
        result = explain_alert(self.alert, authorized_bank_id=BANK)
        self.assertIn("Remplacée", result["answer"])

    def test_brief_orders_open_alerts_by_priority_then_time_in_the_selected_window(self) -> None:
        high = {**self.alert, "alert_id": "ALR_0012", "start": END, "priority": "haute"}
        earlier = {**high, "alert_id": "ALR_0013", "start": "2026-11-06T17:00:00+01:00"}
        alerts = [
            self.alert, high, earlier,
            {**self.alert, "alert_id": "ALR_0020", "bank_id": "BNK_02"},
            {**self.alert, "alert_id": "ALR_0021", "status": "prise_en_compte"},
            {**self.alert, "alert_id": "ALR_0022", "status": "remplacee"},
            {**self.alert, "alert_id": "ALR_0023", "start": "2026-11-05T18:00:00+01:00", "end": "2026-11-05T21:00:00+01:00"},
            {**self.alert, "alert_id": "ALR_0024", "start": "2026-11-07T00:00:00+01:00", "end": "2026-11-07T03:00:00+01:00"},
        ]

        result = summarize_alerts(alerts, authorized_bank_id=BANK, as_of=AS_OF)

        self.assertEqual(result["status"], "ok")
        self.assertEqual([item["id"] for item in result["sources"]], ["ALR_0013", "ALR_0012", "ALR_0006"])
        self.assertIn(self.alert["suggested_action"], result["answer"])
        self.assertNotIn("BNK_02", result["answer"])

    def test_brief_can_read_authorized_consolidated_scope(self) -> None:
        result = summarize_alerts(
            [self.alert, {**self.alert, "alert_id": "ALR_0007", "bank_id": "BNK_02"}],
            authorized_bank_id="ALL", as_of=AS_OF,
        )
        self.assertEqual([item["bank_id"] for item in result["sources"]], [BANK, "BNK_02"])

    def test_brief_distinguishes_no_open_alerts_from_unavailable_data(self) -> None:
        for alerts, expected in (([], "no_alerts"), (None, "unavailable")):
            with self.subTest(expected=expected):
                self.assertEqual(summarize_alerts(alerts, authorized_bank_id=BANK, as_of=AS_OF)["status"], expected)

    def test_forecast_explains_an_exact_hour_in_algiers_time(self) -> None:
        snapshot = {**self.forecast, "points": [{**self.forecast["points"][0], "scenario_yhat": 2900}]}
        result = explain_forecast_hour(
            snapshot, authorized_bank_id=BANK, channel=CHANNEL, at="2026-11-06T09:00:00Z",
        )

        self.assertIn("06/11/2026 à 10:00", result["answer"])
        self.assertIn("1\u202f983,4 tx/h", result["answer"])
        self.assertNotIn("2\u202f900", result["answer"])
        self.assertIn("Niveau habituel de 1\u202f465 tx/h", result["answer"])
        self.assertEqual(result["sources"][0]["ts"], START)

    def test_forecast_does_not_fill_in_a_missing_hour(self) -> None:
        result = explain_forecast_hour(self.forecast, authorized_bank_id=BANK, channel=CHANNEL, at=END)
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["sources"], [])

    def test_watchlist_applies_minimum_volume_and_includes_a_bound_at_the_threshold(self) -> None:
        borderline = {"ts": START, "yhat": 80, "lo": 60, "hi": 100, "normal": 70, "is_peak": False}
        self.forecast["points"] = [
            {**borderline, "ts": END, "hi": 99},
            {**borderline, "ts": "2026-11-06T11:00:00+01:00", "yhat": 100},
            {**borderline, "ts": "2026-11-06T12:00:00+01:00", "is_peak": True},
            borderline,
            {**borderline, "ts": FORECAST_AS_OF},
        ]

        result = forecast_watchlist(self.forecast, self.rule, authorized_bank_id=BANK, channel=CHANNEL)

        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["hours"], [{"ts": START, "yhat": 80, "lo": 60, "hi": 100, "threshold": 100}])
        self.assertIn("Le volume estimé à 80 tx/h reste sous le seuil de 100 tx/h", result["answer"])
        self.assertEqual(result["sources"][0]["ts"], START)

    def test_watchlist_applies_the_absolute_threshold_with_or_without_a_usual_level(self) -> None:
        self.rule["abs_threshold"] = 110
        for normal in (100, None):
            with self.subTest(normal=normal):
                self.forecast["points"] = [{"ts": START, "yhat": 105, "lo": 95, "hi": 115, "normal": normal, "is_peak": False}]
                result = forecast_watchlist(self.forecast, self.rule, authorized_bank_id=BANK, channel=CHANNEL)
                self.assertEqual(result["hours"][0]["threshold"], 110)

    def test_watchlist_uses_the_same_calibrated_relative_threshold_as_alerts(self) -> None:
        self.forecast["points"] = [{
            "ts": "2026-11-01T00:00:00+01:00", "yhat": 105, "lo": 95, "hi": 120, "normal": 100, "is_peak": False,
        }]
        result = forecast_watchlist(
            self.forecast, self.rule, authorized_bank_id=BANK, channel=CHANNEL, margins=[1.15 / 1.30],
        )
        self.assertEqual(result["status"], "ok")
        self.assertAlmostEqual(result["hours"][0]["threshold"], 115)

    def test_watchlist_distinguishes_no_crossing_from_missing_evidence(self) -> None:
        point = {"ts": START, "yhat": 105, "lo": 95, "hi": 120, "normal": 100, "is_peak": False}
        self.forecast["points"] = [point]
        self.assertEqual(
            forecast_watchlist(self.forecast, self.rule, authorized_bank_id=BANK, channel=CHANNEL)["status"],
            "no_watch",
        )
        for forecast, rule in (
            ({**self.forecast, "points": [{**point, "hi": None}]}, self.rule),
            ({**self.forecast, "points": [{**point, "normal": None}]}, self.rule),
            (self.forecast, None),
            ({**self.forecast, "bank_id": "BNK_02"}, self.rule),
        ):
            with self.subTest(forecast=forecast, rule=rule):
                result = forecast_watchlist(forecast, rule, authorized_bank_id=BANK, channel=CHANNEL)
                self.assertEqual(result["status"], "unavailable")
                self.assertEqual(result["sources"], [])

    def test_overlap_only_reports_visible_bank_declarations_with_shared_channels(self) -> None:
        events = [
            {**self.event, "status": "en_attente"},
            {**self.event, "event_id": "DEC_0060", "bank_id": "BNK_02"},
            {**self.event, "event_id": "DEC_0061", "status": "rejete"},
            {**self.event, "event_id": "DEC_0062", "channels": ["GAB"]},
            {**self.event, "event_id": "DEC_0063", "start": AS_OF, "end": "2026-11-06T09:00:00+01:00"},
            {**self.event, "event_id": "CAL_0010", "source": "calendar", "bank_id": None},
        ]

        result = find_event_overlaps(events, authorized_bank_id=BANK, start=START, end=END, channels=[CHANNEL])

        self.assertEqual(result["status"], "ok")
        self.assertIn("Chevauchements possibles", result["answer"])
        self.assertEqual([item["id"] for item in result["sources"]], ["DEC_0051"])
        self.assertEqual(result["events"][0]["shared_channels"], [CHANNEL])

    def test_overlap_distinguishes_a_checked_period_from_missing_data(self) -> None:
        for events, expected in (([], "no_overlap"), (None, "unavailable")):
            with self.subTest(expected=expected):
                result = find_event_overlaps(events, authorized_bank_id=BANK, start=START, end=END, channels=[CHANNEL])
                self.assertEqual(result["status"], expected)

    def test_overlap_rejects_a_reversed_period(self) -> None:
        result = find_event_overlaps([self.event], authorized_bank_id=BANK, start=END, end=START, channels=[CHANNEL])
        self.assertEqual(result["status"], "unavailable")
