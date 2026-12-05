import unittest

import pandas as pd

from cpcb_aqi_windows import (
    CPCBSourceSemantics,
    CPCBWindowError,
    build_cpcb_pollutant_windows,
)


def semantics(**overrides):
    values = {
        "review_status": "verified",
        "timezone": "Asia/Kolkata",
        "timestamp_label_convention": "interval_end",
        "record_cadence_minutes": 60,
        "value_semantics": "hourly_mean_concentration",
        "partial_hour_handling": "excluded",
        "units": {
            "PM2.5": "ug/m3", "PM10": "ug/m3", "NO2": "ug/m3",
            "SO2": "ug/m3", "CO": "mg/m3", "O3": "ug/m3",
            "NH3": "ug/m3", "Pb": "ug/m3",
        },
        "evidence_reference": "CPCB export guide, section 4",
        "evidence_summary": "Reviewed specification says hourly interval means.",
    }
    values.update(overrides)
    return CPCBSourceSemantics(**values)


def hourly_rows(pollutant, values, *, start="2026-11-01 01:00"):
    stamps = pd.date_range(start=start, periods=len(values), freq="h")
    return pd.DataFrame({
        "station": "BTM Layout",
        "timestamp": stamps,
        "pollutant": pollutant,
        "value": values,
    })


class CPCBAQIWindowTests(unittest.TestCase):
    def test_24_hour_pollutant_requires_16_valid_hours(self):
        rows = hourly_rows("PM2.5", list(range(1, 17)))
        result = build_cpcb_pollutant_windows(
            rows, station="BTM Layout",
            issue_time="2026-11-01T17:00:00+05:30", semantics=semantics(),
        )
        self.assertEqual(result["PM2.5"]["valid_hours"], 16)
        self.assertAlmostEqual(result["PM2.5"]["concentration"], 8.5)

    def test_15_valid_hours_withholds_24_hour_mean(self):
        rows = hourly_rows("PM2.5", list(range(1, 16)))
        result = build_cpcb_pollutant_windows(
            rows, station="BTM Layout",
            issue_time="2026-11-01T16:00:00+05:30", semantics=semantics(),
        )
        self.assertEqual(result["PM2.5"]["valid_hours"], 15)
        self.assertIsNone(result["PM2.5"]["concentration"])

    def test_8_hour_pollutant_uses_complete_eight_hour_mean(self):
        rows = hourly_rows("CO", [0.5] * 8, start="2026-11-01 10:00")
        older = hourly_rows("CO", [0.4] * 8, start="2026-11-01 02:00")
        rows = pd.concat([older, rows], ignore_index=True)
        result = build_cpcb_pollutant_windows(
            rows, station="BTM Layout",
            issue_time="2026-11-01T18:00:00+05:30", semantics=semantics(),
        )
        self.assertEqual(result["CO"]["valid_hours"], 16)
        self.assertAlmostEqual(result["CO"]["concentration"], 0.5)

    def test_incomplete_8_hour_window_is_withheld(self):
        rows = hourly_rows("O3", [50] * 7, start="2026-11-01 11:00")
        older = hourly_rows("O3", [40] * 9, start="2026-11-01 02:00")
        rows = pd.concat([older, rows], ignore_index=True)
        result = build_cpcb_pollutant_windows(
            rows, station="BTM Layout",
            issue_time="2026-11-01T18:00:00+05:30", semantics=semantics(),
        )
        self.assertEqual(result["O3"]["valid_hours"], 16)
        self.assertIsNone(result["O3"]["concentration"])

    def test_interval_start_labels_are_shifted_to_availability_time(self):
        rows = hourly_rows("PM2.5", [10] * 16, start="2026-11-01 00:00")
        result = build_cpcb_pollutant_windows(
            rows, station="BTM Layout",
            issue_time="2026-11-01T16:00:00+05:30",
            semantics=semantics(timestamp_label_convention="interval_start"),
        )
        self.assertEqual(result["PM2.5"]["valid_hours"], 16)

    def test_pre_averaged_source_values_are_rejected(self):
        rows = hourly_rows("PM2.5", [10] * 16)
        with self.assertRaises(CPCBWindowError):
            build_cpcb_pollutant_windows(
                rows, station="BTM Layout",
                issue_time="2026-11-01T17:00:00+05:30",
                semantics=semantics(value_semantics="cpcb_running_24h_average"),
            )

    def test_unverified_metadata_is_rejected(self):
        rows = hourly_rows("PM2.5", [10] * 16)
        with self.assertRaises(CPCBWindowError):
            build_cpcb_pollutant_windows(
                rows, station="BTM Layout",
                issue_time="2026-11-01T17:00:00+05:30",
                semantics=semantics(review_status="unverified"),
            )

    def test_duplicate_hourly_records_are_rejected(self):
        rows = hourly_rows("PM2.5", [10] * 16)
        rows = pd.concat([rows, rows.iloc[[0]]], ignore_index=True)
        with self.assertRaises(CPCBWindowError):
            build_cpcb_pollutant_windows(
                rows, station="BTM Layout",
                issue_time="2026-11-01T17:00:00+05:30", semantics=semantics(),
            )

    def test_issue_time_must_be_timezone_aware(self):
        rows = hourly_rows("PM2.5", [10] * 16)
        with self.assertRaises(CPCBWindowError):
            build_cpcb_pollutant_windows(
                rows, station="BTM Layout",
                issue_time="2026-11-01 17:00", semantics=semantics(),
            )


if __name__ == "__main__":
    unittest.main()
