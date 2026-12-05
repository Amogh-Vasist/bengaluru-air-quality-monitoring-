import tempfile
import unittest
from pathlib import Path

import pandas as pd

from data_quality import build_observation_quality_report
from scripts.run_phase_shift_v1 import (
    main,
    parse_horizons,
    save_evaluation_artifacts,
    validate_cpcb_inputs,
)


class PhaseShiftRunnerTests(unittest.TestCase):
    def test_runner_blocks_when_verified_metadata_file_is_missing(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(SystemExit) as raised:
                main([], project_root=Path(directory))
            self.assertEqual(raised.exception.code, 2)

    def test_horizons_are_parsed_and_deduplicated(self):
        self.assertEqual(parse_horizons("1, 6,24"), (1, 6, 24))
        with self.assertRaises(Exception):
            parse_horizons("1,0")
        with self.assertRaises(Exception):
            parse_horizons("1,1")

    def test_missing_network_station_blocks_runner(self):
        observations = pd.DataFrame({
            "station": ["Bapuji Nagar"],
            "timestamp": [pd.Timestamp("2026-01-01 00:00")],
            "pollutant": ["PM2.5"],
            "value": [20.0],
        })
        issues = validate_cpcb_inputs(
            observations, pd.DataFrame(), pd.DataFrame()
        )
        self.assertTrue(any("Missing spatial-network stations" in issue for issue in issues))

    def test_source_workbook_diagnostics_block_evaluation(self):
        observations = pd.DataFrame({
            "station": ["Bapuji Nagar"],
            "timestamp": [pd.Timestamp("2026-01-01 00:00")],
            "pollutant": ["PM2.5"],
            "value": [20.0],
        })
        audit = pd.DataFrame({
            "Details": ["Sheet1: invalid timestamps=2, non-numeric=1, negative=0"]
        })
        issues = validate_cpcb_inputs(observations, audit, pd.DataFrame())
        self.assertTrue(any("invalid timestamps" in issue for issue in issues))
        self.assertTrue(any("non-numeric" in issue for issue in issues))

    def test_extreme_value_review_does_not_assume_measurement_units(self):
        observations = pd.DataFrame({
            "station": ["Bapuji Nagar"],
            "timestamp": [pd.Timestamp("2026-01-01 00:00")],
            "pollutant": ["PM2.5"],
            "value": [1201.0],
        })
        report = build_observation_quality_report(observations)
        self.assertIn("Values > 1000 (source units; review)", report.columns)
        self.assertNotIn("µg/m³", " ".join(report.columns))
        self.assertEqual(
            report.loc[
                (report["Station"] == "Bapuji Nagar")
                & (report["Pollutant"] == "PM2.5"),
                "Values > 1000 (source units; review)",
            ].iloc[0],
            1,
        )

    def test_artifacts_are_explicitly_offline_and_reproducible(self):
        with tempfile.TemporaryDirectory() as directory:
            result = {
                "status": "offline_evaluation_only_not_a_live_forecaster",
                "training_end": pd.Timestamp("2026-01-02"),
                "test_start": pd.Timestamp("2026-01-03"),
                "models": {"station|PM2.5|1h": {"status": "baseline_only"}},
                "metrics": pd.DataFrame([{"MAE": 2.0}]),
                "manifest": {"source": "CPCB only"},
            }
            save_evaluation_artifacts(result, pd.DataFrame([{"quality": "ok"}]), Path(directory))
            self.assertTrue((Path(directory) / "phase_shift_metrics.csv").is_file())
            self.assertTrue((Path(directory) / "data_quality.csv").is_file())
            self.assertTrue((Path(directory) / "model_diagnostics.json").is_file())
            self.assertTrue((Path(directory) / "experiment_manifest.json").is_file())


if __name__ == "__main__":
    unittest.main()
