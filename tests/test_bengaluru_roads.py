import unittest
from unittest.mock import Mock, patch

from bengaluru_roads import (
    BENGALURU_OVERPASS_AREA_ID,
    OVERPASS_QUERIES,
    _queries,
    fetch_bengaluru_roads,
    nearest_road_to_point,
)


class NearestRoadSelectionTests(unittest.TestCase):
    def setUp(self):
        self.road = {
            "type": "Feature",
            "bbox": [77.5945, 12.9715, 77.5955, 12.9715],
            "geometry": {
                "type": "LineString",
                "coordinates": [
                    [77.5945, 12.9715],
                    [77.5955, 12.9715],
                ],
            },
            "properties": {"road_name": "Test Road", "osm_id": "123"},
        }
        self.road_data = {
            "type": "FeatureCollection",
            "features": [self.road],
        }

    def test_click_on_road_resolves_feature(self):
        result = nearest_road_to_point(
            self.road_data, latitude=12.9715, longitude=77.5950
        )
        self.assertIsNotNone(result)
        self.assertIs(result["feature"], self.road)
        self.assertAlmostEqual(result["distance_m"], 0.0, places=6)

    def test_click_near_road_resolves_within_tolerance(self):
        result = nearest_road_to_point(
            self.road_data,
            latitude=12.9716,
            longitude=77.5950,
            max_distance_m=20.0,
        )
        self.assertIsNotNone(result)
        self.assertLessEqual(result["distance_m"], 20.0)

    def test_click_outside_tolerance_returns_none(self):
        result = nearest_road_to_point(
            self.road_data,
            latitude=12.9730,
            longitude=77.5950,
            max_distance_m=45.0,
        )
        self.assertIsNone(result)

    def test_bbox_skips_distant_features(self):
        distant = {
            "type": "Feature",
            "bbox": [77.60, 12.98, 77.61, 12.98],
            "geometry": {
                "type": "LineString",
                "coordinates": [[77.60, 12.98], [77.61, 12.98]],
            },
            "properties": {"road_name": "Distant Road", "osm_id": "456"},
        }
        result = nearest_road_to_point(
            {"type": "FeatureCollection", "features": [distant, self.road]},
            latitude=12.9715,
            longitude=77.5950,
        )
        self.assertIsNotNone(result)
        self.assertIs(result["feature"], self.road)


class OverpassBoundaryQueryTests(unittest.TestCase):
    @staticmethod
    def response(elements):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"elements": elements}
        return response

    def test_primary_query_uses_direct_area_id(self):
        self.assertEqual(BENGALURU_OVERPASS_AREA_ID, 3_607_902_476)
        self.assertIn("area:3607902476", OVERPASS_QUERIES[0])
        self.assertNotIn("map_to_area", OVERPASS_QUERIES[0])
        self.assertIn("rel(7902476)", OVERPASS_QUERIES[1])
        self.assertIn("primary|secondary|tertiary", OVERPASS_QUERIES[0])
        self.assertNotIn('["highway"~', _queries(include_local_roads=True)[0])

    @patch("bengaluru_roads.requests.post")
    def test_empty_primary_result_falls_back_to_next_endpoint(self, post):
        way = {
            "type": "way",
            "id": 123,
            "tags": {"highway": "primary", "name": "Test Road"},
            "geometry": [
                {"lon": 77.5945, "lat": 12.9715},
                {"lon": 77.5955, "lat": 12.9715},
            ],
        }
        post.side_effect = [
            self.response([]),
            self.response([way]),
        ]

        result = fetch_bengaluru_roads()

        self.assertEqual(len(result["features"]), 1)
        self.assertEqual(result["features"][0]["properties"]["road_name"], "Test Road")
        self.assertEqual(post.call_count, 2)
        self.assertEqual(post.call_args_list[0].kwargs["timeout"], (5, 15))
        self.assertIn("area:3607902476", post.call_args_list[0].kwargs["data"]["data"])

    @patch("bengaluru_roads.requests.post")
    def test_all_empty_results_raise_clear_error(self, post):
        post.return_value = self.response([])

        with self.assertRaisesRegex(RuntimeError, "area 3607902476"):
            fetch_bengaluru_roads()


if __name__ == "__main__":
    unittest.main()
