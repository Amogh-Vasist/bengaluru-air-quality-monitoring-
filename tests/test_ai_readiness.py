import tempfile
import unittest
from pathlib import Path

import pandas as pd

from cpcb_excel_data import EXPECTED_STATION_FILES, load_cpcb_observations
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
        self.assertEqual(len(report), 64)
        self.assertTrue((report["Status"] == "No observations").all())
        self.assertTrue((report["Observations"] == 0).all())

    def test_rejects_missing_columns(self):
        with self.assertRaisesRegex(ValueError, "missing required columns"):
            build_observation_quality_report(pd.DataFrame({"station": []}))


class WorkbookParserTests(unittest.TestCase):
    def test_real_excel_layout_parses_and_reports_conflicting_duplicates(self):
        with tempfile.TemporaryDirectory() as directory:
            workbook = Path(directory) / "Bapuji Nagar.xlsx"
            pd.DataFrame([
                ["Date", "PM2.5 (µg/m³)", "PM10 (µg/m³)"],
                ["01/11/2026 00:00", 25, 40],
                ["01/11/2026 00:00", 27, 42],
                ["01/11/2026 01:00", 30, 45],
            ]).to_excel(workbook, index=False, header=False)

            observations, audit, _ = load_cpcb_observations(directory)

        self.assertEqual(set(observations["pollutant"]), {"PM2.5", "PM10"})
        self.assertEqual(len(observations), 4)
        row = audit[audit["Station"] == "Bapuji Nagar"].iloc[0]
        self.assertEqual(row["Duplicate rows removed from dashboard view"], 2)
        self.assertEqual(row["Conflicting duplicate groups"], 2)
        quality = build_observation_quality_report(observations, audit)
        pm25 = quality[
            (quality["Station"] == "Bapuji Nagar")
            & (quality["Pollutant"] == "PM2.5")
        ].iloc[0]
        self.assertEqual(pm25["Duplicate timestamps"], 1)
        self.assertEqual(pm25["Conflicting duplicate timestamps"], 1)

    def test_negative_values_are_excluded_and_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            workbook = Path(directory) / "Hebbal.xlsx"
            pd.DataFrame([
                ["Date", "PM2.5", "PM10"],
                ["01/11/2026 00:00", -5, 20],
                ["01/11/2026 01:00", 15, 25],
            ]).to_excel(workbook, index=False, header=False)

            observations, audit, _ = load_cpcb_observations(directory)

        self.assertFalse((observations["value"] < 0).any())
        details = audit.loc[audit["Station"] == "Hebbal", "Details"].iloc[0]
        self.assertIn("negative=1", details)


class RepositoryWorkbookIntegrationTests(unittest.TestCase):
    def test_all_committed_station_workbooks_are_parsed(self):
        repository_root = Path(__file__).resolve().parents[1]
        missing_files = [
            filename for filename in EXPECTED_STATION_FILES.values()
            if not (repository_root / filename).is_file()
        ]
        self.assertEqual(missing_files, [], "Expected CPCB workbooks are missing")

        observations, audit, _ = load_cpcb_observations(repository_root)
        status_by_station = audit.set_index("Station")["Status"].to_dict()
        self.assertEqual(
            {station: status_by_station.get(station) for station in EXPECTED_STATION_FILES},
            {station: "Parsed" for station in EXPECTED_STATION_FILES},
            "Every supplied workbook should parse against its actual committed layout",
        )
        self.assertEqual(set(observations["station"]), set(EXPECTED_STATION_FILES))
        self.assertFalse(observations["timestamp"].isna().any())
        non_hourly = (
            (observations["timestamp"].dt.minute != 0)
            | (observations["timestamp"].dt.second != 0)
            | (observations["timestamp"].dt.microsecond != 0)
        ).sum()
        self.assertEqual(
            int(non_hourly), 0,
            "The supplied CPCB workbooks were described as hourly; "
            "non-hour-aligned records need review before training",
        )
        self.assertFalse((observations["value"] < 0).any())
        self.assertFalse(
            observations.duplicated(["station", "timestamp", "pollutant"]).any()
        )


class StationMetadataTests(unittest.TestCase):
    def test_registry_matches_all_workbooks_including_btm_layout(self):
        self.assertEqual(len(STATION_REGISTRY), 8)
        self.assertIn("BTM Layout", STATION_REGISTRY)
        self.assertEqual(len(build_station_metadata_audit()), 8)

    def test_official_station_ids_and_operators_are_recorded(self):
        self.assertEqual(STATION_REGISTRY["BTM Layout"]["official_station_id"], "site_162")
        self.assertEqual(STATION_REGISTRY["BTM Layout"]["operator"], "CPCB")
        self.assertEqual(STATION_REGISTRY["Bapuji Nagar"]["official_station_id"], "site_1553")
        self.assertEqual(STATION_REGISTRY["Bapuji Nagar"]["operator"], "KSPCB")

    def test_six_supplied_coordinate_records_and_two_unresolved_stations(self):
        issues = validate_station_metadata()
        self.assertEqual(len(issues), 2)
        self.assertTrue(any("Peenya" in issue for issue in issues))
        self.assertTrue(any("Hombegowda Nagar" in issue for issue in issues))
        for station in ("Bapuji Nagar", "BTM Layout", "Hebbal", "Jayanagar", "Jigani", "Silk Board"):
            self.assertIsNotNone(STATION_REGISTRY[station]["latitude"])
            self.assertIsNotNone(STATION_REGISTRY[station]["longitude"])
            self.assertIn("data.gov.in", STATION_REGISTRY[station]["coordinate_source_url"])


if __name__ == "__main__":
    unittest.main()
