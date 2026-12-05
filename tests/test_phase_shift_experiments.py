import unittest

import pandas as pd

from phase_shift_experiments import build_experiment_manifest, evaluate_naive_baselines


class BaselineExperimentTests(unittest.TestCase):
    def setUp(self):
        timestamps = pd.date_range("2026-11-01", periods=240, freq="h")
        self.frame = pd.DataFrame({
            "station": "Test station",
            "timestamp": timestamps,
            "pollutant": "PM2.5",
            "value": [float(i % 24) for i in range(len(timestamps))],
        })

    def test_chronological_rolling_origin_baselines(self):
        result = evaluate_naive_baselines(self.frame, horizons=(1, 6, 24))
        self.assertEqual(set(result["Baseline"]), {"persistence", "seasonal_naive_24h"})
        self.assertTrue((result["Test start"] >= "2026-11-01T00:00:00").all())
        self.assertTrue((result["Evaluated forecasts"] > 0).all())

    def test_gaps_are_not_imputed(self):
        gapped = self.frame.drop(index=[220, 221]).reset_index(drop=True)
        result = evaluate_naive_baselines(gapped, horizons=(1,))
        persistence = result[result["Baseline"] == "persistence"].iloc[0]
        self.assertLess(persistence["Evaluated forecasts"], persistence["Test targets"])

    def test_duplicate_keys_are_rejected(self):
        duplicate = pd.concat([self.frame, self.frame.iloc[[0]]], ignore_index=True)
        with self.assertRaises(ValueError):
            evaluate_naive_baselines(duplicate)

    def test_negative_values_are_rejected(self):
        invalid = self.frame.copy()
        invalid.loc[0, "value"] = -1
        with self.assertRaises(ValueError):
            evaluate_naive_baselines(invalid)

    def test_future_leaking_seasonal_baseline_omitted(self):
        result = evaluate_naive_baselines(self.frame, horizons=(30,))
        self.assertEqual(set(result["Baseline"]), {"persistence"})

    def test_manifest_requires_confirmed_aggregation(self):
        with self.assertRaises(ValueError):
            build_experiment_manifest(
                source_timezone="Asia/Kolkata",
                hourly_aggregation="unknown",
                value_semantics="hourly concentration",
                input_files=["station.xlsx"],
            )

    def test_manifest_records_source_semantics(self):
        manifest = build_experiment_manifest(
            source_timezone="Asia/Kolkata",
            hourly_aggregation="documented arithmetic mean of source intervals",
            value_semantics="hourly mean concentration, not pre-averaged AQI",
            input_files=["station.xlsx"],
        )
        self.assertEqual(manifest["imputation"], "none")
        self.assertEqual(manifest["source_timezone"], "Asia/Kolkata")
        self.assertEqual(manifest["source"], "CPCB only")


if __name__ == "__main__":
    unittest.main()
