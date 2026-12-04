import unittest

from bengaluru_roads import nearest_road_to_point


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


if __name__ == "__main__":
    unittest.main()
