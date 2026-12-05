import unittest
from unittest.mock import Mock

import pandas as pd
import requests

from supabase_live_store import (
    SupabaseLiveStore,
    SupabaseLiveStoreError,
    store_from_config,
)


class SupabaseLiveStoreTests(unittest.TestCase):
    def make_result(self):
        return {
            "requested_hour_cpcb": "2026-12-05T10:00:00Z",
            "retrieved_at_utc": "2026-12-05T04:31:00+00:00",
            "metrics": pd.DataFrame([{
                "Station": "BTM Layout",
                "Station ID": "site_162",
                "Pollutant": "PM2.5",
                "Unit": "µg/m³",
                "Average": 25.1,
                "Minimum": 20.0,
                "Maximum": 30.0,
                "Metric reported time": "Last 24 hours",
                "Station last update": "05-12-2026 10:30",
            }]),
            "history": pd.DataFrame([{
                "Station": "BTM Layout",
                "Station ID": "site_162",
                "Pollutant": "PM2.5",
                "Timestamp": "2026-12-05 10:00",
                "Value": 24.5,
            }]),
        }

    def test_upserts_metric_and_chart_rows(self):
        session = Mock()
        response = Mock()
        response.json.side_effect = [[{"id": 1}], [{"id": 2}]]
        response.raise_for_status.return_value = None
        session.post.return_value = response
        store = SupabaseLiveStore(
            "https://project.supabase.co", "service-role-secret", session=session
        )

        saved = store.save_fetch_result(self.make_result(), "scheduled")

        self.assertEqual(saved, {"metric_snapshots": 1, "chart_points": 1})
        self.assertEqual(session.post.call_count, 2)
        first = session.post.call_args_list[0]
        self.assertIn("/cpcb_live_metric_snapshots", first.args[0])
        self.assertEqual(
            first.kwargs["params"]["on_conflict"],
            "station_id,pollutant,source_update_key",
        )
        row = first.kwargs["json"][0]
        self.assertEqual(row["station_id"], "site_162")
        self.assertEqual(row["average_value"], 25.1)
        self.assertEqual(row["capture_source"], "scheduled")
        second = session.post.call_args_list[1]
        self.assertEqual(
            second.kwargs["params"]["on_conflict"],
            "station_id,pollutant,source_timestamp_raw",
        )
        self.assertEqual(second.kwargs["json"][0]["source_timestamp_raw"], "2026-12-05 10:00")

    def test_missing_metric_values_remain_null(self):
        session = Mock()
        response = Mock()
        response.json.return_value = []
        response.raise_for_status.return_value = None
        session.post.return_value = response
        store = SupabaseLiveStore("https://project.supabase.co", "secret", session=session)
        result = self.make_result()
        result["metrics"].loc[0, "Average"] = float("nan")
        store.save_fetch_result(result)
        self.assertIsNone(session.post.call_args_list[0].kwargs["json"][0]["average_value"])

    def test_invalid_source_or_missing_metadata_rejected(self):
        with self.assertRaises(ValueError):
            SupabaseLiveStore("http://project.supabase.co", "secret")
        store = SupabaseLiveStore("https://project.supabase.co", "secret")
        result = self.make_result()
        result["requested_hour_cpcb"] = ""
        with self.assertRaises(SupabaseLiveStoreError):
            store.save_fetch_result(result)

    def test_database_errors_do_not_leak_response_body(self):
        session = Mock()
        session.post.side_effect = requests.HTTPError("secret-bearing body")
        store = SupabaseLiveStore("https://project.supabase.co", "secret", session=session)
        with self.assertRaisesRegex(SupabaseLiveStoreError, "Supabase write failed"):
            store.save_fetch_result(self.make_result())

    def test_config_builder_returns_none_when_not_configured(self):
        self.assertIsNone(store_from_config({}, {}))
        store = store_from_config(
            {"url": "https://project.supabase.co", "service_role_key": "secret"}, {}
        )
        self.assertIsInstance(store, SupabaseLiveStore)


if __name__ == "__main__":
    unittest.main()
