"""Tests for CPCB AQI breakpoints and eligibility rules."""
import unittest

from cpcb_aqi import calculate_cpcb_aqi, calculate_sub_index


class CPCBAQITests(unittest.TestCase):
    def test_pm25_example_interpolates_to_approximately_75(self):
        self.assertEqual(calculate_sub_index("PM2.5", 45), 75)

    def test_all_eight_pollutants_have_breakpoints(self):
        examples = {
            "PM2.5": 30, "PM10": 50, "NO2": 40, "SO2": 40,
            "CO": 1.0, "O3": 50, "NH3": 200, "Pb": 0.5,
        }
        self.assertEqual(
            {name: calculate_sub_index(name, value) for name, value in examples.items()},
            {name: 50 for name in examples},
        )

    def test_severe_values_are_capped_at_500(self):
        self.assertEqual(calculate_sub_index("PM2.5", 900), 500)
        self.assertEqual(calculate_sub_index("CO", 90), 500)

    def test_negative_and_non_finite_concentrations_are_rejected(self):
        for value in (-1, float("nan"), float("inf")):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    calculate_sub_index("PM10", value)

    def test_unknown_pollutant_is_rejected(self):
        with self.assertRaises(ValueError):
            calculate_sub_index("Benzene", 10)

    def test_subindex_requires_at_least_16_valid_hours(self):
        result = calculate_cpcb_aqi({
            "PM2.5": {"concentration": 45, "valid_hours": 15},
            "PM10": {"concentration": 60, "valid_hours": 16},
            "NO2": {"concentration": 50, "valid_hours": 16},
        })
        self.assertIsNone(result["sub_indices"]["PM2.5"]["sub_index"])
        self.assertEqual(result["sub_indices"]["PM2.5"]["status"], "insufficient_data")
        self.assertEqual(result["status"], "insufficient_pollutant_coverage")

    def test_composite_requires_three_pollutants_and_one_pm(self):
        two_pollutants = calculate_cpcb_aqi({
            "PM2.5": {"concentration": 45, "valid_hours": 16},
            "NO2": {"concentration": 50, "valid_hours": 16},
        })
        no_pm = calculate_cpcb_aqi({
            "NO2": {"concentration": 50, "valid_hours": 16},
            "SO2": {"concentration": 40, "valid_hours": 16},
            "NH3": {"concentration": 200, "valid_hours": 16},
        })
        self.assertIsNone(two_pollutants["aqi"])
        self.assertIsNone(no_pm["aqi"])

    def test_composite_uses_highest_valid_subindex(self):
        result = calculate_cpcb_aqi({
            "PM2.5": {"concentration": 45, "valid_hours": 24},
            "PM10": {"concentration": 80, "valid_hours": 24},
            "NO2": {"concentration": 250, "valid_hours": 24},
        })
        self.assertEqual(result["status"], "valid")
        self.assertEqual(result["aqi"], result["sub_indices"]["NO2"]["sub_index"])
        self.assertEqual(result["dominant_pollutant"], "NO2")
        self.assertEqual(result["category"], "Poor")

    def test_ozone_high_eight_hour_value_requires_one_hour_exception_value(self):
        missing = calculate_cpcb_aqi({
            "PM2.5": {"concentration": 20, "valid_hours": 24},
            "PM10": {"concentration": 30, "valid_hours": 24},
            "O3": {"concentration": 220, "valid_hours": 24},
        })
        supplied = calculate_cpcb_aqi({
            "PM2.5": {"concentration": 20, "valid_hours": 24},
            "PM10": {"concentration": 30, "valid_hours": 24},
            "O3": {
                "concentration": 220,
                "valid_hours": 24,
                "ozone_1h_concentration": 300,
            },
        })
        self.assertIsNone(missing["sub_indices"]["O3"]["sub_index"])
        self.assertEqual(missing["sub_indices"]["O3"]["status"], "missing_ozone_1h_exception_value")
        self.assertIsNotNone(supplied["sub_indices"]["O3"]["sub_index"])

    def test_co_and_ozone_use_eight_hour_windows(self):
        result = calculate_cpcb_aqi({
            "CO": {"concentration": 0.8, "valid_hours": 16},
            "O3": {"concentration": 40, "valid_hours": 16},
            "PM2.5": {"concentration": 20, "valid_hours": 16},
        })
        self.assertEqual(result["sub_indices"]["CO"]["averaging_window"], "8-hour")
        self.assertEqual(result["sub_indices"]["O3"]["averaging_window"], "8-hour")


if __name__ == "__main__":
    unittest.main()
