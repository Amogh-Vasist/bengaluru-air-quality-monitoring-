import tempfile
import unittest
from pathlib import Path

import pandas as pd
from openpyxl import Workbook

from cpcb_workbook_audit import build_cpcb_workbook_audit


class CpcbWorkbookAuditTests(unittest.TestCase):
    def test_reports_structure_without_claiming_value_semantics(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Station.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "Hourly data"
            sheet.append(["CPCB export"])
            sheet.append(["Date", "PM2.5 (ug/m3)", "PM10 (ug/m3)"])
            sheet.append([pd.Timestamp("2026-11-01 00:00").to_pydatetime(), 20, 40])
            sheet.append([pd.Timestamp("2026-11-01 01:00").to_pydatetime(), 21, 41])
            sheet["D1"] = "=1+1"
            hidden = workbook.create_sheet("Notes")
            hidden.sheet_state = "hidden"
            workbook.properties.creator = "Test creator"
            workbook.save(path)

            observations = pd.DataFrame({
                "station": ["Station", "Station"],
                "timestamp": pd.to_datetime([
                    "2026-11-01 00:00", "2026-11-01 01:00"
                ]),
                "pollutant": ["PM2.5", "PM2.5"],
                "value": [20.0, 21.0],
            })
            result = build_cpcb_workbook_audit(
                directory,
                observations=observations,
                expected_files={"Station": "Station.xlsx"},
            )
            row = result.iloc[0]
            self.assertEqual(row["Inspection status"], "Inspected")
            self.assertIn("Hourly data", row["Sheet names"])
            self.assertIn("Notes", row["Hidden sheets"])
            self.assertIn("PM2.5", row["CPCB pollutant header labels"])
            self.assertIn("ug/m3", row["Header unit text"])
            self.assertEqual(row["Most common observed timestamp spacing"], "0 days 01:00:00")
            self.assertEqual(row["Timestamp timezone evidence"], "Naive timestamps; timezone is not encoded")
            self.assertEqual(row["Creator"], "Test creator")
            self.assertEqual(row["Formula cells"], 1)
            self.assertEqual(
                row["Value semantics"],
                "Not inferable from workbook structure alone",
            )

    def test_missing_workbook_is_reported_without_failing(self):
        with tempfile.TemporaryDirectory() as directory:
            result = build_cpcb_workbook_audit(
                directory, expected_files={"Station": "missing.xlsx"}
            )
            self.assertEqual(result.iloc[0]["Inspection status"], "Missing")
            self.assertEqual(
                result.iloc[0]["Value semantics"],
                "Not inferable from workbook structure alone",
            )


if __name__ == "__main__":
    unittest.main()
