
import numpy as np


# Bengaluru station reference metadata.
# Coordinates and environmental indices are retained from your supplied code.
# Verify station operational status and coordinates against CPCB/KSPCB records
# before describing these as currently active official monitoring stations.

BENGALURU_STATIONS = {
    "Central Silk Board": {
        "lat": 12.9173, "lon": 77.6228, "tpi": 0.10, "dust": 0.95, "comm": 0.90
    },
    "Jayanagar 5th Block": {
        "lat": 12.9209, "lon": 77.5849, "tpi": 0.30, "dust": 0.25, "comm": 0.30
    },
    "Hebbal": {
        "lat": 13.0358, "lon": 77.5970, "tpi": -0.40, "dust": 0.75, "comm": 0.65
    },
    "Peenya": {
        "lat": 13.0270, "lon": 77.5155, "tpi": 0.20, "dust": 0.85, "comm": 0.95
    },
    "Bapuji Nagar": {
        "lat": 12.9519, "lon": 77.5397, "tpi": -0.50, "dust": 0.80, "comm": 0.60
    },
    "Hombegowda Nagar": {
        "lat": 12.9385, "lon": 77.5913, "tpi": 0.20, "dust": 0.35, "comm": 0.45
    },
    "Kadabesanahalli": {
        "lat": 12.9352, "lon": 77.6819, "tpi": -0.60, "dust": 0.90, "comm": 0.95
    },
    "RVCE-Mailasandra": {
        "lat": 12.9237, "lon": 77.4987, "tpi": -0.30, "dust": 0.45, "comm": 0.40
    },
    "City Railway Station": {
        "lat": 12.9756, "lon": 77.5697, "tpi": -0.20, "dust": 0.85, "comm": 0.85
    },
    "Sanegurava Halli": {
        "lat": 12.9903, "lon": 77.5432, "tpi": 0.10, "dust": 0.55, "comm": 0.50
    },
    "Jigani": {
        "lat": 12.7824, "lon": 77.6358, "tpi": 0.00, "dust": 0.70, "comm": 0.85
    },
    "Shivapura Peenya": {
        "lat": 13.0185, "lon": 77.5030, "tpi": 0.20, "dust": 0.80, "comm": 0.90
    },
    "Kasturi Nagar": {
        "lat": 13.0055, "lon": 77.6593, "tpi": -0.10, "dust": 0.50, "comm": 0.45
    },
    "KAVIKA Mysore Road": {
        "lat": 12.9467, "lon": 77.5303, "tpi": -0.40, "dust": 0.85, "comm": 0.70
    },
}


def _valid_number(value):
    """Return True if a value is a finite number."""
    try:
        return value is not None and np.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def calc_cpcb_aqi(pm25, pm10):
    """
    Calculate an indicative particulate-only AQI using CPCB PM2.5 and
    PM10 breakpoint bands.

    IMPORTANT:
    This is not a complete official CPCB AQI calculation because it does
    not include the other required pollutants.
    """

    def sub_index(concentration, breakpoints):
        if not _valid_number(concentration):
            return None

        concentration = max(0.0, float(concentration))

        for low, high, index_low, index_high in breakpoints:
            if low <= concentration <= high:
                return (
                    index_low
                    + (index_high - index_low)
                    * (concentration - low)
                    / (high - low)
                )

        if concentration > breakpoints[-1][1]:
            return 500.0

        return 0.0

    bp_pm25 = [
        (0, 30, 0, 50),
        (30, 60, 50, 100),
        (60, 90, 100, 200),
        (90, 120, 200, 300),
        (120, 250, 300, 400),
        (250, 500, 400, 500),
    ]

    bp_pm10 = [
        (0, 50, 0, 50),
        (50, 100, 50, 100),
        (100, 250, 100, 200),
        (250, 350, 200, 300),
        (350, 430, 300, 400),
        (430, 600, 400, 500),
    ]

    pm25_index = sub_index(pm25, bp_pm25)
    pm10_index = sub_index(pm10, bp_pm10)

    available = [
        value for value in (pm25_index, pm10_index)
        if value is not None
    ]

    if not available:
        return None

    return int(round(max(available)))


def haversine_km_and_bearing(lat1, lon1, lat2, lon2):
    """
    Calculate great-circle distance in kilometres and compass bearing
    from point 1 to point 2.
    """

    values = [lat1, lon1, lat2, lon2]

    if not all(_valid_number(value) for value in values):
        raise ValueError("Coordinates must be valid finite numbers.")

    lat1, lon1, lat2, lon2 = map(float, values)

    phi1 = np.radians(lat1)
    phi2 = np.radians(lat2)

    dphi = np.radians(lat2 - lat1)
    dlambda = np.radians(lon2 - lon1)

    a = (
        np.sin(dphi / 2.0) ** 2
        + np.cos(phi1)
        * np.cos(phi2)
        * np.sin(dlambda / 2.0) ** 2
    )

    a = np.clip(a, 0.0, 1.0)

    distance_km = (
        2.0
        * 6371.0
        * np.arctan2(np.sqrt(a), np.sqrt(1.0 - a))
    )

    y = np.sin(dlambda) * np.cos(phi2)

    x = (
        np.cos(phi1) * np.sin(phi2)
        - np.sin(phi1)
        * np.cos(phi2)
        * np.cos(dlambda)
    )

    bearing = (np.degrees(np.arctan2(y, x)) + 360.0) % 360.0

    return float(distance_km), float(bearing)


def compute_wind_lag_and_alignment(
    dist_km,
    bearing_s_to_t,
    wind_dir_deg,
    wind_speed_kmh
):
    """
    Calculate wind alignment and estimated transport lag.

    Open-Meteo wind direction represents the direction wind comes FROM.
    It is converted to the direction wind travels TO.
    """

    if not all(
        _valid_number(value)
        for value in (
            dist_km,
            bearing_s_to_t,
            wind_dir_deg,
            wind_speed_kmh,
        )
    ):
        raise ValueError("Wind and distance inputs must be finite numbers.")

    dist_km = max(0.0, float(dist_km))
    wind_dir_deg = float(wind_dir_deg) % 360.0
    wind_speed_kmh = max(0.0, float(wind_speed_kmh))

    wind_to_deg = (wind_dir_deg + 180.0) % 360.0

    angle_diff = np.radians(
        float(bearing_s_to_t) - wind_to_deg
    )

    alignment = float(np.cos(angle_diff))

    effective_speed = max(
        wind_speed_kmh * max(alignment, 0.0),
        1.5
    )

    if alignment > 0.35:
        lag_hours = int(
            np.clip(
                np.round(dist_km / effective_speed),
                0,
                4
            )
        )
    else:
        lag_hours = 0

    return lag_hours, alignment


def build_pair_features(
    target_meta,
    source_meta,
    wind_dir_deg,
    wind_speed_kmh,
    hour_of_day
):
    """
    Construct the original seven-feature phase-shift coupling vector.

    Returns:
        features: numpy array with exactly seven features
        lag_hours: estimated wind transport lag
    """

    required_keys = ("lat", "lon", "tpi", "dust", "comm")

    for name, metadata in (
        ("target_meta", target_meta),
        ("source_meta", source_meta),
    ):
        for key in required_keys:
            if key not in metadata or not _valid_number(metadata[key]):
                raise ValueError(
                    f"{name} is missing a valid '{key}' value."
                )

    if not _valid_number(hour_of_day):
        raise ValueError("hour_of_day must be a valid number.")

    hour_of_day = int(hour_of_day) % 24

    distance_km, bearing = haversine_km_and_bearing(
        source_meta["lat"],
        source_meta["lon"],
        target_meta["lat"],
        target_meta["lon"],
    )

    lag_hours, wind_alignment = compute_wind_lag_and_alignment(
        distance_km,
        bearing,
        wind_dir_deg,
        wind_speed_kmh,
    )

    # 0-degree similarity triggers
    dust_similarity = (
        1.0 - abs(
            float(target_meta["dust"])
            - float(source_meta["dust"])
        )
    )

    comm_similarity = (
        1.0 - abs(
            float(target_meta["comm"])
            - float(source_meta["comm"])
        )
    )

    # 180-degree inverse triggers
    is_inversion_hour = (
        1.0 if (hour_of_day >= 20 or hour_of_day <= 7)
        else 0.0
    )

    tpi_contrast = (
        float(target_meta["tpi"])
        - float(source_meta["tpi"])
    ) * is_inversion_hour

    comm_contrast = (
        float(target_meta["comm"])
        - float(source_meta["comm"])
    )

    features = np.array(
        [
            np.exp(-distance_km / 8.0),
            wind_alignment,
            dust_similarity,
            comm_similarity,
            tpi_contrast,
            comm_contrast,
            is_inversion_hour,
        ],
        dtype=np.float64,
    )

    return features, lag_hours


class PhaseShiftCouplingModel:
    """
    Signed, wind-lagged spatial coupling model.

    Maps seven pairwise features to signed weights in [-1, +1].
    The absolute sum of weights is normalised to at most 1.
    """

    N_FEATURES = 7

    DEFAULT_THETA = np.array(
        [0.6, 0.5, 0.7, 0.4, -0.8, -0.3, 0.1],
        dtype=np.float64,
    )

    def __init__(self, theta=None):
        if theta is None:
            self.theta = self.DEFAULT_THETA.copy()
        else:
            theta = np.asarray(theta, dtype=np.float64).reshape(-1)

            if theta.size != self.N_FEATURES:
                raise ValueError(
                    f"Expected {self.N_FEATURES} model parameters, "
                    f"received {theta.size}."
                )

            if not np.all(np.isfinite(theta)):
                raise ValueError("Model parameters must be finite.")

            self.theta = theta.copy()

    def predict_weights(self, X_pairs):
        """Return signed, normalised coupling weights."""

        X_pairs = np.asarray(X_pairs, dtype=np.float64)

        if X_pairs.size == 0:
            return np.array([], dtype=np.float64)

        if X_pairs.ndim != 2 or X_pairs.shape[1] != self.N_FEATURES:
            raise ValueError(
                f"X_pairs must have shape (n, {self.N_FEATURES})."
            )

        if not np.all(np.isfinite(X_pairs)):
            raise ValueError("Feature matrix contains invalid values.")

        raw_scores = X_pairs @ self.theta

        weights = np.tanh(raw_scores)

        normalisation = np.sum(np.abs(weights))

        if normalisation > 1.0:
            weights = weights / normalisation

        return weights

    def predict_residual(
        self,
        target_meta,
        active_stations,
        wind_dir_deg,
        wind_speed_kmh,
        hour_of_day
    ):
        """
        Estimate the target corridor's residual from active monitoring
        stations and their lagged residual histories.

        Each active station should contain:
            {
                "meta": station_metadata,
                "lagged_residuals": {0: value, 1: value, ...}
            }
        """

        if not active_stations:
            return 0.0

        feature_list = []
        residual_list = []

        for station in active_stations:
            if "meta" not in station:
                continue

            features, lag_hours = build_pair_features(
                target_meta,
                station["meta"],
                wind_dir_deg,
                wind_speed_kmh,
                hour_of_day,
            )

            lagged_map = station.get("lagged_residuals", {})

            residual = lagged_map.get(
                lag_hours,
                lagged_map.get(0, 0.0)
            )

            if not _valid_number(residual):
                residual = 0.0

            feature_list.append(features)
            residual_list.append(float(residual))

        if not feature_list:
            return 0.0

        X_pairs = np.vstack(feature_list)

        weights = self.predict_weights(X_pairs)

        return float(
            np.dot(weights, np.asarray(residual_list, dtype=np.float64))
        )
