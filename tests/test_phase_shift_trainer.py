import unittest

import numpy as np
import pandas as pd

from phase_shift_trainer import evaluate_phase_shift_v1


class PhaseShiftTrainerTests(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(19)
        timestamps = pd.date_range("2026-01-01", periods=180, freq="h")
        source = np.cumsum(rng.normal(0, 1, len(timestamps))) + 40
        target = np.r_[source[0], source[:-1]] + rng.normal(0, 0.4, len(timestamps)) + 3
        self.frame = pd.DataFrame([
            {"station": station, "timestamp": timestamp,
             "pollutant": "PM2.5", "value": float(value)}
            for station, values in (("Bapuji Nagar", source), ("BTM Layout", target))
            for timestamp, value in zip(timestamps, values)
        ])
        self.manifest = {
            "source_timezone": "Asia/Kolkata",
            "hourly_aggregation": "test fixture with one value per hour",
            "value_semantics": "test fixture values; not CPCB measurements",
            "input_files": ["unit-test-fixture.xlsx"],
        }

    def test_runs_chronological_offline_evaluation(self):
        result = evaluate_phase_shift_v1(
            self.frame, manifest=self.manifest, horizons=(1,),
            min_train_timestamps=48, min_lag_pairs=24, min_fit_rows=12,
        )
        self.assertEqual(result["status"], "offline_evaluation_only_not_a_live_forecaster")
        self.assertLess(result["training_end"], result["test_start"])
        self.assertFalse(result["metrics"].empty)
        self.assertIn("persistence", set(result["metrics"]["Model"]))
        self.assertIn("phase_shift_empirical", set(result["metrics"]["Model"]))

    def test_unknown_value_semantics_are_rejected(self):
        manifest = dict(self.manifest, value_semantics="unknown")
        with self.assertRaises(ValueError):
            evaluate_phase_shift_v1(
                self.frame, manifest=manifest, horizons=(1,),
                min_train_timestamps=48,
            )

    def test_duplicate_observation_keys_are_rejected(self):
        duplicate = pd.concat([self.frame, self.frame.iloc[[0]]], ignore_index=True)
        with self.assertRaises(ValueError):
            evaluate_phase_shift_v1(
                duplicate, manifest=self.manifest, horizons=(1,),
                min_train_timestamps=48,
            )

    def test_non_hour_aligned_timestamps_are_rejected(self):
        invalid = self.frame.copy()
        invalid.loc[0, "timestamp"] += pd.Timedelta(minutes=15)
        with self.assertRaises(ValueError):
            evaluate_phase_shift_v1(
                invalid, manifest=self.manifest, horizons=(1,),
                min_train_timestamps=48,
            )


if __name__ == "__main__":
    unittest.main()
