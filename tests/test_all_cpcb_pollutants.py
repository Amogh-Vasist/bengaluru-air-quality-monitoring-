"""Parser tests for all eight CPCB AQI pollutants."""
import unittest
import pandas as pd
from cpcb_excel_data import _parse_sheet

class AllPollutantParserTests(unittest.TestCase):
    def test_parses_all_eight_pollutants_with_unit_headers(self):
        raw = pd.DataFrame([
            ["Date", "PM2.5 (µg/m3)", "PM10 (µg/m3)", "NO2 (µg/m3)", "SO2 (µg/m3)", "CO (mg/m3)", "O3 (µg/m3)", "NH3 (µg/m3)", "Pb (µg/m3)"],
            ["30/11/2026 01:00", 12, 24, 18, 4, 0.7, 11, 3, 0.02],
        ])
        parsed, status = _parse_sheet(raw, "Bapuji Nagar")
        self.assertIsNotNone(parsed)
        self.assertEqual(set(parsed["pollutant"]), {"PM2.5", "PM10", "NO2", "SO2", "CO", "O3", "NH3", "Pb"})
        self.assertEqual(len(parsed), 8)
        self.assertIn("CPCB pollutant", status)

    def test_missing_pollutant_columns_are_not_fabricated(self):
        raw = pd.DataFrame([["Date", "PM2.5"], ["30/11/2026 01:00", 12]])
        parsed, _ = _parse_sheet(raw, "Hebbal")
        self.assertEqual(set(parsed["pollutant"]), {"PM2.5"})

if __name__ == "__main__":
    unittest.main()