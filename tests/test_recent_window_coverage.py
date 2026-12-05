"""Tests for fixed-window CPCB observation completeness."""
import unittest
import pandas as pd
from data_quality import build_recent_window_coverage_report

class RecentWindowCoverageTests(unittest.TestCase):
    def test_counts_missing_hours_in_fixed_window(self):
        end = pd.Timestamp("2026-11-30 23:00")
        observations = pd.DataFrame([{"station":"Bapuji Nagar","timestamp":end-pd.Timedelta(hours=o),"pollutant":"PM2.5","value":10.0} for o in (0,1,3)])
        report = build_recent_window_coverage_report(observations, window_hours=4, window_end=end)
        row = report.loc[(report["Station"]=="Bapuji Nagar") & (report["Pollutant"]=="PM2.5")].iloc[0]
        self.assertEqual(row["Expected hourly slots"],4)
        self.assertEqual(row["Unique aligned hourly observations"],3)
        self.assertEqual(row["Missing hourly slots"],1)
        self.assertEqual(row["Coverage (%)"],75.0)

    def test_non_hour_aligned_timestamp_does_not_count(self):
        observations = pd.DataFrame([{"station":"BTM Layout","timestamp":pd.Timestamp("2026-11-30 22:30"),"pollutant":"PM10","value":20.0}])
        report = build_recent_window_coverage_report(observations, window_hours=2, window_end=pd.Timestamp("2026-11-30 23:00"))
        row = report.loc[(report["Station"]=="BTM Layout") & (report["Pollutant"]=="PM10")].iloc[0]
        self.assertEqual(row["Unique aligned hourly observations"],0)
        self.assertEqual(row["Missing hourly slots"],2)

    def test_duplicate_rows_are_reported(self):
        ts = pd.Timestamp("2026-11-30 23:00")
        observations = pd.DataFrame([{"station":"Hebbal","timestamp":ts,"pollutant":"PM10","value":20.0},{"station":"Hebbal","timestamp":ts,"pollutant":"PM10","value":21.0}])
        report = build_recent_window_coverage_report(observations, window_hours=1, window_end=ts)
        row = report.loc[(report["Station"]=="Hebbal") & (report["Pollutant"]=="PM10")].iloc[0]
        self.assertEqual(row["Unique aligned hourly observations"],1)
        self.assertEqual(row["Duplicate rows in window"],1)
        self.assertEqual(row["Conflicting duplicate timestamps"],1)

    def test_empty_data_reports_zero_coverage_for_all_station_pollutants(self):
        observations = pd.DataFrame(columns=["station","timestamp","pollutant","value"])
        report = build_recent_window_coverage_report(observations, window_hours=5)
        self.assertEqual(len(report),16)
        self.assertTrue((report["Coverage (%)"]==0.0).all())
        self.assertTrue((report["Missing hourly slots"]==5).all())

if __name__ == "__main__":
    unittest.main()