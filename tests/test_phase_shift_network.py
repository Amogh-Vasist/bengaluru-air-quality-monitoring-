import unittest

from phase_shift_network import SPATIAL_STATION_NAMES, build_six_station_network


class SixStationNetworkTests(unittest.TestCase):
    def test_six_nodes_and_all_directed_pairs(self):
        graph = build_six_station_network()
        self.assertEqual(len(graph["stations"]), 6)
        self.assertEqual(len(graph["directed_pairs"]), 30)
        self.assertEqual(set(graph["stations"]), set(SPATIAL_STATION_NAMES))
        self.assertTrue(all(pair["distance_km"] > 0 for pair in graph["directed_pairs"]))

    def test_unresolved_station_is_not_in_spatial_network(self):
        graph = build_six_station_network()
        self.assertNotIn("Peenya", graph["stations"])
        self.assertNotIn("Hombegowda Nagar", graph["stations"])

    def test_missing_coordinate_provenance_blocks_network(self):
        registry = {
            name: {
                "latitude": 12.0, "longitude": 77.0,
                "coordinate_source_url": "https://example.invalid",
            }
            for name in SPATIAL_STATION_NAMES
        }
        registry["Jigani"]["coordinate_source_url"] = None
        with self.assertRaises(ValueError):
            build_six_station_network(registry)


if __name__ == "__main__":
    unittest.main()
