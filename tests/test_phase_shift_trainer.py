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
        self.assertEqual(len(result["folds"]), 3)
        self.assertEqual(set(result["metrics"]["Fold"]), {1, 2, 3})
        for fold in result["folds"]:
            self.assertLess(fold["training_end"], fold["test_start"])
        self.assertIn("persistence", set(result["metrics"]["Model"]))
        self.assertIn("phase_shift_empirical", set(result["metrics"]["Model"]))
        self.assertIn("seasonal_naive_24h", set(result["metrics"]["Model"]))
        persistence = result["metrics"].query("Model == 'persistence'")
        phase = result["metrics"].query("Model == 'phase_shift_empirical'")
        self.assertEqual(
            persistence["Evaluated forecasts"].tolist(),
            phase["Evaluated forecasts"].tolist(),
        )

    def test_cross_fold_summary_reports_paired_skill_and_pooled_metrics(self):
        result = evaluate_phase_shift_v1(
            self.frame, manifest=self.manifest, horizons=(1,),
            min_train_timestamps=48, min_lag_pairs=24, min_fit_rows=12,
        )
        metrics = result["metrics"]
        phase = metrics.query("Model == 'phase_shift_empirical'")
        persistence = metrics.query("Model == 'persistence'")
        self.assertEqual(
            phase["MAE skill vs persistence (%)"].notna().sum(), len(phase)
        )
        self.assertTrue(
            metrics.loc[metrics["Model"] == "seasonal_naive_24h",
                        "MAE skill vs persistence (%)"].isna().all()
        )
        summary = result["fold_summary"]
        phase_summary = summary.query("Model == 'phase_shift_empirical'")
        self.assertEqual(phase_summary["Folds evaluated"].min(), 3)
        self.assertEqual(
            phase_summary["Evaluated forecasts"].tolist(),
            persistence.groupby(
                ["Station", "Pollutant", "Horizon (hours)"]
            )["Evaluated forecasts"].sum().tolist(),
        )
        self.assertTrue(phase_summary["MAE skill vs persistence (%)"].notna().all())
        self.assertTrue((phase_summary["Evaluation coverage (%)"] <= 100).all())

    def test_fitted_lags_must_be_available_at_forecast_issue_time(self):
        result = evaluate_phase_shift_v1(
            self.frame, manifest=self.manifest, horizons=(6,),
            min_train_timestamps=48, min_lag_pairs=24, min_fit_rows=12,
        )
        self.assertEqual(set(result["metrics"]["Fold"]), {1, 2, 3})
        for model in result["models"].values():
            for details in model["source_lags"].values():
                self.assertGreaterEqual(details["lag_hours"], 6)
            for feature_name in model["couplings"]:
                lag = int(feature_name.rsplit("__lag_", 1)[1].removesuffix("h"))
                self.assertGreaterEqual(lag, 6)

    def test_folds_have_disjoint_test_windows_and_expanding_training(self):
        result = evaluate_phase_shift_v1(
            self.frame, manifest=self.manifest, horizons=(1,),
            min_train_timestamps=48, fold_count=3,
        )
        folds = result["folds"]
        self.assertEqual(len(folds), 3)
        self.assertEqual(len({(f["test_start"], f["test_end"]) for f in folds}), 3)
        self.assertLess(folds[0]["training_timestamps"], folds[1]["training_timestamps"])
        self.assertLess(folds[1]["training_timestamps"], folds[2]["training_timestamps"])
        self.assertLess(folds[0]["test_end"], folds[1]["test_start"])
        self.assertLess(folds[1]["test_end"], folds[2]["test_start"])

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
