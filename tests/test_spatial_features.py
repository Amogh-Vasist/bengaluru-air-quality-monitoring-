import unittest

import numpy as np

from spatial_features import (
    BENGALURU_STATIONS,
    PhaseShiftCouplingModel,
    build_pair_features,
    calc_cpcb_aqi,
    compute_wind_lag_and_alignment,
    haversine_km_and_bearing,
)


class SpatialFeatureTests(unittest.TestCase):
    def test_zero_distance_is_finite(self):
        distance, bearing = haversine_km_and_bearing(
            12.9716, 77.5946, 12.9716, 77.5946
        )
        self.assertAlmostEqual(distance, 0.0, places=8)
        self.assertTrue(np.isfinite(bearing))

    def test_wind_direction_is_converted_from_direction(self):
        # Wind reported FROM north travels toward south.
        lag, alignment = compute_wind_lag_and_alignment(
            10.0, 180.0, 0.0, 10.0
        )
        self.assertGreater(alignment, 0.99)
        self.assertEqual(lag, 1)

    def test_pair_features_have_expected_shape(self):
        target = BENGALURU_STATIONS["Central Silk Board"]
        source = BENGALURU_STATIONS["Hebbal"]
        features, lag = build_pair_features(
            target, source, 90.0, 8.0, 14
        )
        self.assertEqual(features.shape, (7,))
        self.assertTrue(np.all(np.isfinite(features)))
        self.assertGreaterEqual(lag, 0)
        self.assertLessEqual(lag, 4)

    def test_model_weights_are_finite_and_normalised(self):
        model = PhaseShiftCouplingModel()
        X = np.ones((5, PhaseShiftCouplingModel.N_FEATURES))
        weights = model.predict_weights(X)
        self.assertTrue(np.all(np.isfinite(weights)))
        self.assertLessEqual(float(np.sum(np.abs(weights))), 1.0 + 1e-12)

    def test_invalid_feature_shape_is_rejected(self):
        model = PhaseShiftCouplingModel()
        with self.assertRaises(ValueError):
            model.predict_weights(np.ones((3, 6)))

    def test_particulate_aqi_is_explicitly_calculable(self):
        self.assertEqual(calc_cpcb_aqi(30.0, 50.0), 50)
        self.assertIsNone(calc_cpcb_aqi(None, None))


if __name__ == "__main__":
    unittest.main()
