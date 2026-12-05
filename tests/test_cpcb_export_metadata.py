import copy
import unittest

from cpcb_export_metadata import (
    CPCBMetadataError,
    validate_cpcb_export_metadata,
)


def valid_metadata():
    evidence = {
        "evidence_page_or_section": "Section 2.1, page 3",
        "evidence_excerpt_or_summary": "The CPCB export guide explicitly specifies this field.",
    }
    return {
        "source": "CPCB",
        "workbooks": ["Bapuji Nagar.xlsx", "BTM Layout.xlsx"],
        "export": {
            "document_title": "CPCB export specification",
            "document_version_or_date": "Version 1, 2026-10-01",
            "document_url_or_filename": "https://cpcb.nic.in/example-export-spec.pdf",
        },
        "timestamps": {"timezone": "Asia/Kolkata", "interval_label_convention": "Timestamp marks interval end", **evidence},
        "aggregation": {
            "source_record_cadence": "15-minute source records",
            "hourly_aggregation_method": "Arithmetic mean of four quarter-hour records",
            "partial_hour_handling": "Incomplete hours are omitted",
            **evidence,
        },
        "pollutants": {
            name: {
                "unit": "micrograms per cubic metre",
                "value_semantics": "hourly arithmetic mean concentration",
                "averaging_window": "clock-hour interval",
                **evidence,
            }
            for name in ("PM2.5", "PM10", "NO2", "SO2", "CO", "O3", "NH3", "Pb")
        },
        "review": {
            "status": "verified",
            "reviewed_by": "Data review",
            "reviewed_date": "2026-12-05",
        },
    }


class CPCBExportMetadataTests(unittest.TestCase):
    def test_verified_metadata_produces_manifest_values_and_evidence(self):
        result = validate_cpcb_export_metadata(valid_metadata())
        self.assertEqual(result["source_timezone"], "Asia/Kolkata")
        self.assertIn("15-minute source records", result["hourly_aggregation"])
        self.assertIn("PM2.5:", result["value_semantics"])
        self.assertEqual(result["metadata_evidence"]["review"]["status"], "verified")
        self.assertEqual(len(result["input_files"]), 2)

    def test_unreviewed_template_is_blocked(self):
        metadata = valid_metadata()
        metadata["review"]["status"] = "unverified"
        with self.assertRaises(CPCBMetadataError):
            validate_cpcb_export_metadata(metadata)

    def test_missing_evidence_is_blocked(self):
        metadata = valid_metadata()
        metadata["aggregation"]["evidence_excerpt_or_summary"] = None
        with self.assertRaises(CPCBMetadataError):
            validate_cpcb_export_metadata(metadata)

    def test_placeholder_semantics_are_blocked(self):
        metadata = valid_metadata()
        metadata["pollutants"]["PM2.5"]["value_semantics"] = "unknown"
        with self.assertRaises(CPCBMetadataError):
            validate_cpcb_export_metadata(metadata)

    def test_invalid_timezone_is_blocked(self):
        metadata = valid_metadata()
        metadata["timestamps"]["timezone"] = "Bengaluru local time"
        with self.assertRaises(CPCBMetadataError):
            validate_cpcb_export_metadata(metadata)

    def test_missing_pollutant_is_blocked(self):
        metadata = valid_metadata()
        del metadata["pollutants"]["O3"]
        with self.assertRaises(CPCBMetadataError):
            validate_cpcb_export_metadata(metadata)

    def test_review_date_must_be_iso_date(self):
        metadata = valid_metadata()
        metadata["review"]["reviewed_date"] = "yesterday"
        with self.assertRaises(CPCBMetadataError):
            validate_cpcb_export_metadata(metadata)


if __name__ == "__main__":
    unittest.main()
