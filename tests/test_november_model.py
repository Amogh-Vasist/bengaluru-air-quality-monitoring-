import unittest

import numpy as np
import pandas as pd

from november_model import run_november_model_experiment


class NovemberModelExperimentTests(unittest.TestCase):
    def make_data(self):
        rows = []
        stations = [
            "Bapuji Nagar", "BTM Layout", "Hebbal", "Hombegowda Nagar",
            "Jayanagar", "Jigani", "Peenya", "Silk Board",
        ]
        times = pd.date_range("2026-11-01", periods=30 * 24, freq="h")
        for station_index, station in enumerate(stations):
            for index, timestamp in enumerate(times):
                value = 25 + station_index * 2 + 4 * np.sin(index / 9)
                rows.append({
                    "station": station, "timestamp": timestamp,
                    "pollutant": "PM2.5", "value": value,
                })
        # This out-of-window record must not enter November training.
        rows.append({
            "station": stations[0], "timestamp": pd.Timestamp("2026-12-01"),
            "pollutant": "PM2.5", "value": 999,
        })
        return pd.DataFrame(rows)

    def test_pools_all_eight_stations_and_uses_november_only(self):
        report, models = run_november_model_experiment(self.make_data())
        row = report.loc[report["Pollutant"] == "PM2.5"].iloc[0]
        self.assertEqual(row["Stations used"], 8)
        self.assertEqual(row["Status"], "Tested — diagnostic next-record model")
        self.assertGreater(row["Train rows"], 0)
        self.assertGreater(row["Validation rows"], 0)
        self.assertGreater(row["Test rows"], 0)
        self.assertIn("PM2.5", models)

    def test_conflicting_station_pollutant_is_excluded(self):
        data = self.make_data()
        audit = pd.DataFrame([{
            "Station": "Bapuji Nagar",
            "PM2.5 conflicting duplicate groups": 1,
        }])
        report, _ = run_november_model_experiment(data, audit)
        row = report.loc[report["Pollutant"] == "PM2.5"].iloc[0]
        self.assertEqual(row["Stations used"], 7)
        self.assertEqual(row["Excluded station/pollutant pairs"], 1)

    def test_no_synthetic_data_for_empty_input(self):
        empty = pd.DataFrame(columns=["station", "timestamp", "pollutant", "value"])
        report, models = run_november_model_experiment(empty)
        self.assertTrue((report["Status"] == "Insufficient multi-station data").all())
        self.assertEqual(models, {})


if __name__ == "__main__":
    unittest.main()
