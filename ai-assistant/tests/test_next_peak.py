import unittest

from forecast_assistant import answer_next_peak
from forecast_assistant.next_peak import ForecastSnapshot


class NextPeakTests(unittest.TestCase):
    def setUp(self) -> None:
        self.forecast: ForecastSnapshot = {
            "run_id": "RUN_0042",
            "bank_id": "BNK_01",
            "channel": "ECOMMERCE",
            "as_of": "2026-10-31T23:00:00+01:00",
            "points": [
                {"ts": "2026-11-06T18:00:00+01:00", "yhat": 2200, "is_peak": True},
                {"ts": "2026-10-31T23:00:00+01:00", "yhat": 5000, "is_peak": True},
                {"ts": "2026-11-06T09:00:00+01:00", "yhat": 2050, "is_peak": False},
                {
                    "ts": "2026-11-06T10:00:00+01:00",
                    "yhat": 1983.4,
                    "lo": 1650,
                    "hi": 2200,
                    "is_peak": True,
                },
            ],
        }

    def test_reports_the_first_future_peak_and_its_source(self) -> None:
        result = answer_next_peak(self.forecast, authorized_bank_id="BNK_01", channel="ECOMMERCE")

        self.assertEqual(result["status"], "ok")
        self.assertIn("BNK_01 · E-commerce", result["answer"])
        self.assertIn("06/11/2026 à 10:00 (heure d’Alger)", result["answer"])
        self.assertIn("1\u202f983,4 tx/h", result["answer"])
        self.assertIn("de 1\u202f650 à 2\u202f200 tx/h", result["answer"])
        self.assertEqual(result["sources"], [{
            "type": "forecast",
            "id": "RUN_0042",
            "bank_id": "BNK_01",
            "channel": "ECOMMERCE",
            "as_of": "2026-10-31T23:00:00+01:00",
            "ts": "2026-11-06T10:00:00+01:00",
        }])

    def test_reports_no_peak_with_the_end_of_the_forecast(self) -> None:
        for point in self.forecast["points"]:
            point["is_peak"] = False

        result = answer_next_peak(self.forecast, authorized_bank_id="BNK_01", channel="ECOMMERCE")

        self.assertEqual(result["status"], "no_peak")
        self.assertIn("06/11/2026 à 18:00", result["answer"])
        self.assertEqual(result["sources"][0]["id"], "RUN_0042")

    def test_missing_data_is_unavailable(self) -> None:
        variants = [
            None,
            {**self.forecast, "run_id": None},
            {**self.forecast, "points": []},
            {**self.forecast, "points": [self.forecast["points"][1]]},
        ]
        for forecast in variants:
            with self.subTest(forecast=forecast):
                result = answer_next_peak(forecast, authorized_bank_id="BNK_01", channel="ECOMMERCE")
                self.assertEqual(result["status"], "unavailable")
                self.assertEqual(result["sources"], [])

    def test_mismatched_scope_returns_no_forecast_data(self) -> None:
        variants = [
            {**self.forecast, "bank_id": "BNK_02"},
            {**self.forecast, "bank_id": "ALL"},
            {**self.forecast, "channel": "MOBILE"},
        ]
        unavailable = answer_next_peak(None, authorized_bank_id="BNK_01", channel="ECOMMERCE")
        for forecast in variants:
            with self.subTest(bank=forecast["bank_id"], channel=forecast["channel"]):
                result = answer_next_peak(forecast, authorized_bank_id="BNK_01", channel="ECOMMERCE")
                self.assertEqual(result, unavailable)

    def test_accepts_the_consolidated_scope_when_resolved_by_the_caller(self) -> None:
        self.forecast["bank_id"] = "ALL"
        self.forecast["channel"] = "ALL"

        result = answer_next_peak(self.forecast, authorized_bank_id="ALL", channel="ALL")

        self.assertEqual(result["status"], "ok")
        self.assertIn("toutes les banques · tous canaux", result["answer"])
        self.assertEqual(result["sources"][0]["bank_id"], "ALL")

    def test_missing_range_still_allows_a_volume_answer(self) -> None:
        self.forecast["points"][-1].pop("hi")

        result = answer_next_peak(self.forecast, authorized_bank_id="BNK_01", channel="ECOMMERCE")

        self.assertEqual(result["status"], "ok")
        self.assertNotIn("Fourchette", result["answer"])

    def test_uses_algiers_time_for_offsets(self) -> None:
        self.forecast["points"][-1]["ts"] = "2026-11-06T09:00:00Z"

        result = answer_next_peak(self.forecast, authorized_bank_id="BNK_01", channel="ECOMMERCE")

        self.assertIn("06/11/2026 à 10:00 (heure d’Alger)", result["answer"])

    def test_timestamp_without_an_offset_is_unavailable(self) -> None:
        self.forecast["as_of"] = "2026-10-31T23:00:00"

        result = answer_next_peak(self.forecast, authorized_bank_id="BNK_01", channel="ECOMMERCE")

        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["sources"], [])


if __name__ == "__main__":
    unittest.main()
