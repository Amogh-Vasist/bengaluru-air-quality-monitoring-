import base64
import json
import unittest
from unittest.mock import Mock

import pandas as pd
import requests

from cpcb_live_data import (
    CPCBLiveClient,
    CPCBLiveDataError,
    _decode_cpcb_response,
    _normalize_station_response,
    _cpcb_hour_string,
)


class CPCBLiveDataTests(unittest.TestCase):
    def test_decodes_base64_json(self):
        payload = {"metrics": [{"name": "PM2.5", "avg": "23.4"}]}
        encoded = base64.b64encode(json.dumps(payload).encode())
        self.assertEqual(_decode_cpcb_response(encoded), payload)

    def test_accepts_plain_json_response(self):
        self.assertEqual(_decode_cpcb_response(b'{"metrics": []}'), {"metrics": []})

    def test_rejects_invalid_payload(self):
        with self.assertRaises(CPCBLiveDataError):
            _decode_cpcb_response(b"not-json-or-base64")

    def test_cpcb_hour_uses_india_local_clock(self):
        self.assertEqual(
            _cpcb_hour_string("2026-12-05T10:47:00+05:30"),
            "2026-12-05T10:00:00Z",
        )

    def test_naive_as_of_is_rejected(self):
        with self.assertRaises(ValueError):
            _cpcb_hour_string("2026-12-05 10:00")

    def test_normalizes_metrics_and_history(self):
        payload = {
            "lastUpdate": "05-12-2026 10:30",
            "metrics": [{"name": "PM2.5", "avg": "25.1", "min": "20", "max": "30",
                         "avgDesc": "Last 24 hours"}],
            "chartData": [[["Time", "PM2.5"], ["2026-12-05 10:00", "24.5"]]],
        }
        metrics, history, update_time = _normalize_station_response(
            "BTM Layout", "site_162", payload
        )
        self.assertEqual(metrics[0]["Average"], 25.1)
        self.assertEqual(metrics[0]["Station last update"], "05-12-2026 10:30")
        self.assertEqual(history[0]["Value"], 24.5)
        self.assertEqual(update_time, "05-12-2026 10:30")


    def test_null_metric_values_are_preserved_as_missing(self):
        payload = {
            "metrics": [{"name": "PM2.5", "avg": None, "min": "--", "max": "nan"}]
        }
        metrics, _, _ = _normalize_station_response("BTM Layout", "site_162", payload)
        self.assertIsNone(metrics[0]["Average"])
        self.assertIsNone(metrics[0]["Minimum"])
        self.assertIsNone(metrics[0]["Maximum"])

    def test_requires_metrics_list(self):
        with self.assertRaises(CPCBLiveDataError):
            _normalize_station_response("BTM Layout", "site_162", {})

    def test_station_request_encodes_station_and_time(self):
        session = Mock()
        payload = {"metrics": [{"name": "PM2.5", "avg": 20}]}
        response = Mock()
        response.content = base64.b64encode(json.dumps(payload).encode())
        response.raise_for_status.return_value = None
        session.post.return_value = response
        client = CPCBLiveClient(session=session)
        result = client.fetch_station(
            "site_162", as_of="2026-12-05T10:47:00+05:30"
        )
        self.assertEqual(result, payload)
        kwargs = session.post.call_args.kwargs
        decoded = json.loads(base64.b64decode(kwargs["data"]))
        self.assertEqual(decoded, {
            "station_id": "site_162", "date": "2026-12-05T10:00:00Z"
        })
        self.assertEqual(kwargs["cookies"], {"ccr_public": "A"})
        self.assertIs(kwargs["verify"], True)


    def test_bengaluru_fetch_keeps_station_failures_isolated(self):
        session = Mock()
        payload = {"metrics": [{"name": "PM2.5", "avg": "21.0"}]}
        response = Mock()
        response.content = base64.b64encode(json.dumps(payload).encode())
        response.raise_for_status.return_value = None
        session.post.side_effect = [response] + [
            requests.HTTPError("station unavailable") for _ in range(7)
        ]
        result = CPCBLiveClient(session=session).fetch_bengaluru(
            as_of="2026-12-05T10:47:00+05:30"
        )
        self.assertEqual(len(result["stations"]), 8)
        self.assertEqual(result["stations"].iloc[0]["Status"], "Data returned")
        self.assertEqual((result["stations"]["Status"] == "Unavailable").sum(), 7)
        self.assertEqual(len(result["metrics"]), 1)


    def test_ssl_error_retries_without_verification(self):
        session = Mock()
        payload = {"metrics": [{"name": "PM2.5", "avg": 20}]}
        response = Mock()
        response.content = base64.b64encode(json.dumps(payload).encode())
        response.raise_for_status.return_value = None
        session.post.side_effect = [requests.exceptions.SSLError("certificate"), response]
        result = CPCBLiveClient(session=session).fetch_station(
            "site_162", as_of="2026-12-05T10:47:00+05:30"
        )
        self.assertEqual(result, payload)
        self.assertIs(session.post.call_args_list[0].kwargs["verify"], True)
        self.assertIs(session.post.call_args_list[1].kwargs["verify"], False)

    def test_station_http_errors_propagate(self):
        session = Mock()
        response = Mock()
        response.raise_for_status.side_effect = requests.HTTPError("blocked")
        session.post.return_value = response
        with self.assertRaises(requests.HTTPError):
            CPCBLiveClient(session=session).fetch_station("site_162")


if __name__ == "__main__":
    unittest.main()
