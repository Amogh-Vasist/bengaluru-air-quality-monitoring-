import unittest
from unittest.mock import Mock, patch

import requests

from bengaluru_roads import (
    NOMINATIM_REVERSE_URL,
    identify_road_at_point,
)


class ReverseGeocodingTests(unittest.TestCase):
    @staticmethod
    def response(payload):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = payload
        return response

    @patch("bengaluru_roads.requests.get")
    def test_click_resolves_road_name_and_osm_identity(self, get):
        get.return_value = self.response(
            {
                "display_name": "MG Road, Bengaluru, Karnataka, India",
                "address": {"road": "MG Road", "city": "Bengaluru"},
                "osm_type": "way",
                "osm_id": 12345,
                "category": "highway",
                "type": "primary",
            }
        )

        result = identify_road_at_point(12.975, 77.606)

        self.assertEqual(result["road_name"], "MG Road")
        self.assertTrue(result["is_road"])
        self.assertEqual(result["osm_id"], "12345")
        self.assertEqual(get.call_args.args[0], NOMINATIM_REVERSE_URL)
        self.assertEqual(get.call_args.kwargs["timeout"], (5, 10))
        self.assertEqual(get.call_args.kwargs["params"]["format"], "jsonv2")

    @patch("bengaluru_roads.requests.get")
    def test_non_road_feature_is_not_misrepresented_as_road(self, get):
        get.return_value = self.response(
            {
                "display_name": "A building, Bengaluru, India",
                "name": "Some building",
                "address": {"building": "A building", "city": "Bengaluru"},
                "osm_type": "way",
                "osm_id": 88,
            }
        )

        result = identify_road_at_point(12.975, 77.606)

        self.assertFalse(result["is_road"])
        self.assertEqual(result["road_name"], "No named road identified at this point")

    def test_invalid_coordinates_are_rejected_before_request(self):
        with patch("bengaluru_roads.requests.get") as get:
            with self.assertRaisesRegex(ValueError, "valid latitude/longitude"):
                identify_road_at_point(120, 77.6)
            get.assert_not_called()

    @patch("bengaluru_roads.requests.get")
    def test_service_failure_has_clear_message(self, get):
        get.side_effect = requests.Timeout("timed out")

        with self.assertRaisesRegex(RuntimeError, "temporarily unavailable"):
            identify_road_at_point(12.975, 77.606)

    @patch("bengaluru_roads.requests.get")
    def test_empty_reverse_result_is_reported(self, get):
        get.return_value = self.response({})

        with self.assertRaisesRegex(RuntimeError, "could not identify"):
            identify_road_at_point(12.975, 77.606)


if __name__ == "__main__":
    unittest.main()
