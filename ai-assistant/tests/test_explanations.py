import unittest

from forecast_assistant import compare_past_event, explain_deviation, explain_forecast, interpret_event_date

BANK = "BNK_01"
CHANNEL = "ECOMMERCE"
ORIGIN = "2026-10-31T23:00:00+01:00"
H1 = "2026-11-01T00:00:00+01:00"
H24 = "2026-11-01T23:00:00+01:00"
H168 = "2026-11-07T23:00:00+01:00"


class ForecastExplanationTests(unittest.TestCase):
    def setUp(self):
        self.point = {
            "ts": H1, "yhat": 1200, "normal": 1000, "baseline": 900,
            "lo": 900, "hi": 1400, "is_peak": True,
        }
        self.event = {
            "event_id": "DEC_0001", "title": "Billetterie", "source": "declared",
            "bank_id": BANK, "status": "approuve", "start": H1, "end": H24,
            "channels": [CHANNEL], "category": "billetterie_en_ligne",
        }
        self.forecast = {
            "run_id": "RUN_0001", "model": "ml9_per_horizon_selection",
            "bank_id": BANK, "channel": CHANNEL, "as_of": ORIGIN,
            "points": [self.point, {**self.point, "ts": H168}, {**self.point, "ts": H24}],
            "explanations": [{"event_id": "DEC_0001", "status": "approuve", "effect_pct": 18}],
        }
        self.metrics = {
            "horizons": [{"horizon": "1h", "model": {"n": 200, "wape": 0.175},
                          "coverage_by_engine": {"model": 0.83}}],
            "by_channel": [{"horizon": "1h", "channel": CHANNEL, "model": {"n": 60, "wape": 0.155}}],
            "feature_importance": [
                {"horizon": "1h", "feature": "event_pay_period", "gain": 0.22},
                {"horizon": "1h", "feature": "day_of_week", "gain": 0.28},
            ],
        }
        self.attribution = {
            "run_id": "RUN_0001", "bank_id": BANK, "channel": CHANNEL, "ts": H1,
            "reference_tx_per_hour": 900,
            "contributions": [
                {"label": "Jour de la semaine", "group": "seasonal", "tx_per_hour": 100},
                {"label": "Billetterie", "group": "event", "event_id": "DEC_0001", "tx_per_hour": 220},
                {"label": "Heure", "group": "seasonal", "tx_per_hour": -20},
            ],
        }

    def explain(self, **options):
        return explain_forecast(self.forecast, authorized_bank_id=BANK, channel=CHANNEL, **options)

    def test_horizon_summary_reuses_saved_main_values(self):
        self.point["scenario_yhat"] = 4000
        reply = self.explain()
        self.assertEqual(reply["status"], "ok")
        self.assertEqual([row["lead_hours"] for row in reply["hours"]], [1, 24, 168])
        self.assertEqual(reply["hours"][0]["vs_usual_pct"], 20)
        self.assertEqual(reply["hours"][0]["seasonal_baseline"], 900)
        self.assertNotIn("4\u202f000", reply["answer"])

    def test_missing_terminal_hour_is_reported(self):
        self.forecast["points"] = [self.point]
        reply = self.explain()
        self.assertEqual(reply["status"], "partial")
        self.assertEqual(len(reply["hours"]), 1)
        self.assertIn("Heures sans prévision enregistrée", reply["answer"])

    def test_manager_and_operations_use_same_forecast_with_different_explanations(self):
        manager = self.explain(at=H1, audience="manager")
        operations = self.explain(at=H1, audience="operations")
        self.assertEqual(manager["hours"][0]["yhat"], operations["hours"][0]["yhat"])
        self.assertIn("Le volume réel peut sortir de cette zone", manager["answer"])
        self.assertIn("Pic de volume attendu", operations["answer"])
        self.assertEqual(operations["sources"][0]["ts"], H1)

    def test_estimated_and_proposed_events_have_separate_uncertainty_notes(self):
        calendar = {**self.event, "bank_id": None, "source": "calendar", "confidence": 0.6}
        events = [
            self.event,
            {**calendar, "event_id": "CAL_0001", "title": "Date lunaire", "status": "estime"},
            {**calendar, "event_id": "CAL_0002", "title": "Match proposé", "status": "propose"},
            {**self.event, "event_id": "DEC_PRIVATE", "bank_id": "BNK_02", "title": "Autre banque"},
        ]
        self.forecast["explanations"].append({"event_id": "CAL_0002", "status": "propose", "effect_pct": 42})
        reply = self.explain(at=H1, visible_events=events, audience="bank_admin")
        self.assertIn("60 %", reply["answer"])
        self.assertIn("« Match proposé » est proposé", reply["answer"])
        self.assertIn("scénario de validation", reply["answer"])
        self.assertIn("Effet estimé de « Billetterie »", reply["answer"])
        self.assertIn("« approuvé »", reply["answer"])
        self.assertNotIn("42 %", reply["answer"])
        self.assertNotIn("Autre banque", reply["answer"])

    def test_evaluation_is_historical_and_distinct_from_point_drivers(self):
        reply = self.explain(at=H1, metrics=self.metrics)
        hour = reply["hours"][0]
        self.assertEqual(hour["confidence"], "historical_evidence")
        self.assertIn("15,5 %", reply["answer"])
        self.assertIn("83 % des points testés", reply["answer"])
        self.assertEqual(hour["evaluation"]["model_feature_importance"][0]["feature"], "day_of_week")
        self.assertEqual(hour["attribution"]["status"], "unavailable")
        self.assertEqual(hour["attribution"]["top_drivers"], [])

    def test_limited_confidence_reports_thin_history(self):
        reply = self.explain(at=H1, metrics=self.metrics, history_span_hours=24)
        self.assertEqual(reply["hours"][0]["confidence"], "limited")
        self.assertIn("moins de quatre semaines", reply["answer"])
        self.assertIn("peu d’éléments", reply["answer"])

    def test_simultaneous_declarations_are_flagged_for_the_same_channel(self):
        pending = {**self.event, "event_id": "DEC_0002", "status": "en_attente"}
        reply = self.explain(at=H1, visible_events=[self.event, pending])
        self.assertIn("Plusieurs déclarations se chevauchent", reply["answer"])
        reply = self.explain(at=H1, visible_events=[
            self.event, {**pending, "channels": ["MOBILE"]},
        ])
        self.assertNotIn("Plusieurs déclarations se chevauchent", reply["answer"])

    def test_point_drivers_report_signed_additive_contributions(self):
        reply = self.explain(at=H1, visible_events=[self.event], attributions=[self.attribution])
        attribution = reply["hours"][0]["attribution"]
        self.assertEqual(attribution["status"], "ok")
        self.assertEqual(attribution["top_drivers"][0]["share_of_forecast_pct"], 18.3)
        self.assertEqual(attribution["top_drivers"][-1]["share_of_forecast_pct"], -1.7)
        self.assertEqual(attribution["breakdown"], {"reference": 900, "event": 220, "seasonal": 80, "other": 0})

    def test_conflicting_attributions_are_flagged(self):
        inconsistent = {**self.attribution, "reference_tx_per_hour": 800}
        reply = self.explain(at=H1, visible_events=[self.event], attributions=[inconsistent])
        self.assertEqual(reply["hours"][0]["attribution"]["status"], "conflict")
        self.assertIn("ne concordent pas", reply["answer"])

    def test_attribution_from_another_run_or_hidden_event_is_unavailable(self):
        reply = self.explain(at=H1, visible_events=[self.event], attributions=[{**self.attribution, "run_id": "RUN_0002"}])
        self.assertEqual(reply["hours"][0]["attribution"]["status"], "unavailable")
        reply = self.explain(at=H1, attributions=[self.attribution])
        self.assertEqual(reply["hours"][0]["attribution"]["status"], "unavailable")
        self.assertNotIn("Billetterie", reply["answer"])

    def test_bank_total_is_scoped_to_the_selected_forecast(self):
        forecast = {**self.forecast, "channel": "ALL"}
        own = explain_forecast(forecast, authorized_bank_id=BANK, channel="ALL", at=H1)
        other = explain_forecast(forecast, authorized_bank_id="BNK_02", channel="ALL", at=H1)
        self.assertEqual(own["status"], "ok")
        self.assertEqual(other["status"], "unavailable")
        self.assertEqual(other["sources"], [])


class EventDateTests(unittest.TestCase):
    def test_vague_date_is_an_estimated_draft_hint(self):
        reply = interpret_event_date("Campagne de paiement AADL vers le 15, à confirmer")
        self.assertEqual(reply["calendar_status_hint"], "estime")
        self.assertEqual(reply["day_of_month"], 15)
        self.assertIn("Confirmez le mois et les horaires", reply["answer"])

    def test_competing_day_hints_are_reported(self):
        reply = interpret_event_date("Vers le 15 ou le 17, à confirmer")
        self.assertEqual(reply["status"], "conflict")
        self.assertEqual(reply["candidate_days"], [15, 17])
        self.assertIsNone(reply["day_of_month"])


class HistoryExplanationTests(unittest.TestCase):
    def test_deviation_cites_hypotheses_in_scope_and_outside_range(self):
        point = {"ts": H1, "yhat": 100, "is_peak": False, "lo": 70, "hi": 125, "observed": 150}
        forecast = {"run_id": "RUN_0001", "bank_id": BANK, "channel": CHANNEL, "as_of": ORIGIN, "points": [point]}
        event = {"event_id": "DEC_0001", "title": "Billetterie", "source": "declared", "bank_id": BANK,
                 "status": "rejete", "start": H1, "end": H24, "channels": [CHANNEL]}
        label = {"label_id": "LBL_1", "label_type": "pic_inexpliqué", "bank_id": "", "channel": CHANNEL,
                 "start_datetime": H1, "end_datetime": H24}
        reply = explain_deviation(
            forecast, authorized_bank_id=BANK, channel=CHANNEL, at=H1,
            visible_events=[
                event, {**event, "event_id": "DEC_0002", "title": "Maintenance prévue",
                        "status": "approuve", "category": "maintenance_ou_incident_planifie"},
                {**event, "event_id": "DEC_PRIVATE", "title": "Privé", "bank_id": "BNK_02"},
            ],
            labels=[label, {**label, "label_id": "LBL_OTHER", "channel": "MOBILE"}],
        )
        self.assertEqual(reply["deviation"]["delta_pct"], 50)
        self.assertTrue(reply["deviation"]["outside_range"])
        self.assertEqual([item["kind"] for item in reply["hypotheses"]],
                         ["rejected_event", "maintenance", "pic_inexplique"])
        self.assertNotIn("Privé", reply["answer"])
        self.assertNotIn("LBL_OTHER", str(reply["sources"]))

    def test_missing_observation_differs_from_an_observed_zero(self):
        point = {"ts": H1, "yhat": 100, "is_peak": False, "lo": 70, "hi": 125, "observed": None}
        forecast = {"run_id": "RUN_0001", "bank_id": BANK, "channel": CHANNEL, "as_of": ORIGIN, "points": [point]}
        reply = explain_deviation(forecast, authorized_bank_id=BANK, channel=CHANNEL, at=H1)
        self.assertEqual(reply["status"], "unavailable")
        point["observed"] = 0
        reply = explain_deviation(forecast, authorized_bank_id=BANK, channel=CHANNEL, at=H1)
        self.assertEqual(reply["deviation"]["delta_pct"], -100)

    def test_recurrent_holiday_compares_only_paired_observed_hours(self):
        forecast = {
            "run_id": "RUN_0001", "bank_id": BANK, "channel": CHANNEL, "as_of": "2026-03-19T23:00:00+01:00",
            "points": [
                {"ts": f"2026-03-20T0{hour}:00:00+01:00", "yhat": yhat, "is_peak": False}
                for hour, yhat in enumerate([100, 140, 200])
            ],
        }
        event = {"event_id": "CAL_2026", "title": "Aïd el-Fitr 2026 (1447 H)", "source": "calendar", "bank_id": None,
                 "status": "confirme", "start": "2026-03-20T00:00:00+01:00", "end": "2026-03-22T23:00:00+01:00",
                 "channels": [CHANNEL], "category": "fete_religieuse"}
        prior = {**event, "event_id": "CAL_2025", "title": "Aïd el-Fitr 2025 (1446 H)",
                 "start": "2025-03-31T00:00:00+01:00", "end": "2025-04-02T23:00:00+01:00"}
        history = {
            "bank_id": BANK, "channel": CHANNEL, "freq": "hour",
            "points": [
                {"ts": f"2025-03-31T0{hour}:00:00+01:00", "value": value}
                for hour, value in enumerate([0, None, 50])
            ],
        }
        reply = compare_past_event(
            forecast, history, authorized_bank_id=BANK, channel=CHANNEL, event_id=event["event_id"],
            visible_events=[event, prior, {**prior, "event_id": "CAL_PRE", "title": "Pré-Aïd el-Fitr 2025 (1446 H)"}],
        )
        self.assertEqual(reply["comparison"]["past_event_id"], "CAL_2025")
        self.assertEqual(reply["comparison"]["matched_hours"], 2)
        self.assertEqual(reply["comparison"]["forecast_mean_tx_per_hour"], 150)
        self.assertEqual(reply["comparison"]["observed_mean_tx_per_hour"], 25)
        self.assertIn("Sur 2 des 3 heures prévues", reply["answer"])
