import unittest

from kspcb_data import KSPCB_STATIONS, identify_kspcb_station, parse_government_records


class KSPCBDataTests(unittest.TestCase):
    def test_scope_contains_exactly_eleven_stations(self):
        self.assertEqual(len(KSPCB_STATIONS), 11)

    def test_official_name_variants_match_kspcb_allowlist(self):
        self.assertEqual(
            identify_kspcb_station("Hebbal, Bengaluru - KSPCB"),
            "Veterinary College (Hebbal)",
        )
        self.assertEqual(
            identify_kspcb_station("Sanegurava Halli, Bengaluru - KSPCB"),
            "Nisarga Bhavan (Saneguruvanahalli)",
        )

    def test_cpcb_station_is_excluded(self):
        self.assertIsNone(
            identify_kspcb_station("BTM Layout, Bengaluru - CPCB")
        )
        self.assertIsNone(
            identify_kspcb_station("Peenya, Bengaluru - CPCB")
        )

    def test_parser_uses_government_avg_value_and_filters_stations(self):
        rows = [
            {
                "station": "Hebbal, Bengaluru - KSPCB",
                "pollutant_id": "PM2.5",
                "avg_value": "24.5",
                "last_update": "04-12-2026 10:00:00",
            },
            {
                "station": "BTM Layout, Bengaluru - CPCB",
                "pollutant_id": "PM2.5",
                "avg_value": "99",
                "last_update": "04-12-2026 10:00:00",
            },
        ]
        parsed = parse_government_records(rows)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed.iloc[0]["station"], "Veterinary College (Hebbal)")
        self.assertEqual(parsed.iloc[0]["value"], 24.5)

    def test_parser_supports_legacy_pollutant_avg(self):
        rows = [
            {
                "station": "KAVIKA, Mysore Road, Bengaluru - KSPCB",
                "pollutant_id": "PM10",
                "pollutant_avg": "61",
                "last_update": "04-12-2026 10:00:00",
            }
        ]
        parsed = parse_government_records(rows)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed.iloc[0]["value"], 61.0)


    def test_empty_government_response_builds_all_eleven_unavailable_rows(self):
        from kspcb_data import build_station_table, empty_observations

        table = build_station_table(empty_observations())
        self.assertEqual(len(table), 11)
        self.assertTrue(
            (table["Latest government observation (IST)"] == "Unavailable").all()
        )
        self.assertTrue(table["PM2.5"].isna().all())
        self.assertTrue(table["PM10"].isna().all())

    def test_malformed_empty_frame_does_not_raise_keyerror(self):
        import pandas as pd
        from kspcb_data import build_station_table

        table = build_station_table(pd.DataFrame())
        self.assertEqual(len(table), 11)
        self.assertTrue(
            (table["Latest government observation (IST)"] == "Unavailable").all()
        )


if __name__ == "__main__":
    unittest.main()
