import unittest

import pandas as pd

from data_quality import build_observation_quality_report
from station_metadata import (
    STATION_REGISTRY,
    build_station_metadata_audit,
    validate_station_metadata,
)


class ObservationQualityTests(unittest.TestCase):
    def test_reports_hourly_gap_without_filling_it(self):
        observations = pd.DataFrame([
            {"station": "Bapuji Nagar", "timestamp": "2026-11-01 00:00", "pollutant": "PM2.5", "value": 20},
            {"station": "Bapuji Nagar", "timestamp": "2026-11-01 02:00", "pollutant": "PM2.5", "value": 30},
        ])
        report = build_observation_quality_report(observations)
        row = report[(report["Station"] == "Bapuji Nagar") & (report["Pollutant"] == "PM2.5")].iloc[0]
        self.assertEqual(row["Observations"], 2)
        self.assertEqual(row["Missing hourly slots (within range)"], 1)
        self.assertEqual(row["Hourly coverage (%)"], 66.7)
        self.assertEqual(row["Status"], "Hourly gaps detected")

    def test_flags_conflicting_duplicates_and_non_hourly_rows(self):
        observations = pd.DataFrame([
            {"station": "Hebbal", "timestamp": "2026-11-01 00:00", "pollutant": "PM10", "value": 40},
            {"station": "Hebbal", "timestamp": "2026-11-01 00:00", "pollutant": "PM10", "value": 45},
            {"station": "Hebbal", "timestamp": "2026-11-01 01:15", "pollutant": "PM10", "value": 50},
        ])
        report = build_observation_quality_report(observations)
        row = report[(report["Station"] == "Hebbal") & (report["Pollutant"] == "PM10")].iloc[0]
        self.assertEqual(row["Duplicate timestamps"], 1)
        self.assertEqual(row["Conflicting duplicate timestamps"], 1)
        self.assertEqual(row["Non-hour-aligned timestamps"], 1)
        self.assertIn("Review:", row["Status"])

    def test_missing_station_and_pollutant_are_not_imputed(self):
        report = build_observation_quality_report(pd.DataFrame(
            columns=["station", "timestamp", "pollutant", "value"]
        ))
        self.assertEqual(len(report), 16)
        self.assertTrue((report["Status"] == "No observations").all())
        self.assertTrue((report["Observations"] == 0).all())

    def test_rejects_missing_columns(self):
        with self.assertRaisesRegex(ValueError, "missing required columns"):
            build_observation_quality_report(pd.DataFrame({"station": []}))


class StationMetadataTests(unittest.TestCase):
    def test_registry_matches_all_workbooks_including_btm_layout(self):
        self.assertEqual(len(STATION_REGISTRY), 8)
        self.assertIn("BTM Layout", STATION_REGISTRY)
        self.assertEqual(len(build_station_metadata_audit()), 8)

    def test_unverified_coordinates_block_spatial_modelling(self):
        issues = validate_station_metadata()
        self.assertEqual(len(issues), 8)
        self.assertTrue(all("coordinates are not verified" in issue for issue in issues))


if __name__ == "__main__":
    unittest.main()
