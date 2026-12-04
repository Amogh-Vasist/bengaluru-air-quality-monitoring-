import numpy as np

# Official Bengaluru CPCB / KSPCB CAAQMS Reference Stations
# tpi: Topographic Position Index [-1 = deep lake valley, +1 = open elevated ridge]
# dust: Road & metro construction dust index [0 = leafy residential, 1 = heavy arterial/construction]
# comm: Daytime commercial/industrial activity [0 = residential evening-active, 1 = daytime hub]
BENGALURU_STATIONS = {
    "Central Silk Board": {"lat": 12.9173, "lon": 77.6228, "tpi": 0.10, "dust": 0.95, "comm": 0.90},
    "Jayanagar 5th Block": {"lat": 12.9209, "lon": 77.5849, "tpi": 0.30, "dust": 0.25, "comm": 0.30},
    "Hebbal": {"lat": 13.0358, "lon": 77.5970, "tpi": -0.40, "dust": 0.75, "comm": 0.65},
    "Peenya": {"lat": 13.0270, "lon": 77.5155, "tpi": 0.20, "dust": 0.85, "comm": 0.95},
    "Bapuji Nagar": {"lat": 12.9519, "lon": 77.5397, "tpi": -0.50, "dust": 0.80, "comm": 0.60},
    "Hombegowda Nagar": {"lat": 12.9385, "lon": 77.5913, "tpi": 0.20, "dust": 0.35, "comm": 0.45},
    "Kadabesanahalli": {"lat": 12.9352, "lon": 77.6819, "tpi": -0.60, "dust": 0.90, "comm": 0.95},
    "RVCE-Mailasandra": {"lat": 12.9237, "lon": 77.4987, "tpi": -0.30, "dust": 0.45, "comm": 0.40},
    "City Railway Station": {"lat": 12.9756, "lon": 77.5697, "tpi": -0.20, "dust": 0.85, "comm": 0.85},
    "Sanegurava Halli": {"lat": 12.9903, "lon": 77.5432, "tpi": 0.10, "dust": 0.55, "comm": 0.50},
    "Jigani": {"lat": 12.7824, "lon": 77.6358, "tpi": 0.00, "dust": 0.70, "comm": 0.85},
    "Shivapura Peenya": {"lat": 13.0185, "lon": 77.5030, "tpi": 0.20, "dust": 0.80, "comm": 0.90},
    "Kasturi Nagar": {"lat": 13.0055, "lon": 77.6593, "tpi": -0.10, "dust": 0.50, "comm": 0.45},
    "KAVIKA Mysore Road": {"lat": 12.9467, "lon": 77.5303, "tpi": -0.40, "dust": 0.85, "comm": 0.70},
}

def calc_cpcb_aqi(pm25, pm10):
    """Calculates official Indian CPCB AQI from PM2.5 and PM10 concentrations."""
    def sub_index(c, breakpoints):
        if c is None or np.isnan(c):
            return 0.0
        for blo, bhi, ilo, ihi in breakpoints:
            if blo <= c <= bhi:
                return ilo + (ihi - ilo) * (c - blo) / (bhi - blo)
        return 500.0

    bp_pm25 = [(0, 30, 0, 50), (30, 60, 51, 100), (60, 90, 101, 200),
               (90, 120, 201, 300), (120, 250, 301, 400), (250, 500, 401, 500)]
    bp_pm10 = [(0, 50, 0, 50), (50, 100, 51, 100), (100, 250, 101, 200),
               (250, 350, 201, 300), (350, 430, 301, 400), (430, 600, 401, 500)]
    return round(max(sub_index(pm25, bp_pm25), sub_index(pm10, bp_pm10)))

def haversine_km_and_bearing(lat1, lon1, lat2, lon2):
    """Calculates distance (km) and compass bearing (degrees) from point 1 to point 2."""
    R = 6371.0
    phi1, phi2 = np.radians(lat1), np.radians(lat2)
    dphi = np.radians(lat2 - lat1)
    dlambda = np.radians(lon2 - lon1)

    a = np.sin(dphi / 2.0) ** 2 + np.cos(phi1) * np.cos(phi2) * np.sin(dlambda / 2.0) ** 2
    dist_km = 2.0 * R * np.arctan2(np.sqrt(a), np.sqrt(1.0 - a))

    y = np.sin(dlambda) * np.cos(phi2)
    x = np.cos(phi1) * np.sin(phi2) - np.sin(phi1) * np.cos(phi2) * np.cos(dlambda)
    bearing = (np.degrees(np.arctan2(y, x)) + 360.0) % 360.0
    return dist_km, bearing

def compute_wind_lag_and_alignment(dist_km, bearing_s_to_t, wind_dir_deg, wind_speed_kmh):
    """Computes 90-degree phase lag (hours) and wind alignment [-1, +1]."""
    wind_to_deg = (wind_dir_deg + 180.0) % 360.0
    angle_diff = np.radians(bearing_s_to_t - wind_to_deg)
    alignment = float(np.cos(angle_diff))

    effective_speed = max(wind_speed_kmh * max(alignment, 0.0), 1.5)
    lag_hours = int(np.clip(np.round(dist_km / effective_speed), 0, 4)) if alignment > 0.35 else 0
    return lag_hours, alignment

def build_pair_features(target_meta, source_meta, wind_dir_deg, wind_speed_kmh, hour_of_day):
    """Constructs the 7-feature pairwise coupling vector for 0°, 90°, and 180° shifts."""
    dist_km, bearing = haversine_km_and_bearing(
        source_meta["lat"], source_meta["lon"],
        target_meta["lat"], target_meta["lon"]
    )
    lag_hrs, wind_align = compute_wind_lag_and_alignment(
        dist_km, bearing, wind_dir_deg, wind_speed_kmh
    )

    # 0-degree similarity triggers (urban twins)
    dust_sim = 1.0 - abs(target_meta["dust"] - source_meta["dust"])
    comm_sim = 1.0 - abs(target_meta["comm"] - source_meta["comm"])

    # 180-degree inverse triggers (valley inversion vs ridge clearing, diurnal shift)
    is_inversion_hour = 1.0 if (hour_of_day >= 20 or hour_of_day <= 7) else 0.0
    tpi_contrast = (target_meta["tpi"] - source_meta["tpi"]) * is_inversion_hour
    comm_contrast = target_meta["comm"] - source_meta["comm"]

    features = np.array([
        np.exp(-dist_km / 8.0),   # Spatial decay
        wind_align,               # Downwind alignment (90° transport)
        dust_sim,                 # 0° road/construction twin similarity
        comm_sim,                 # 0° activity twin similarity
        tpi_contrast,             # 180° valley-vs-ridge inversion contrast
        comm_contrast,            # 180° commercial-vs-residential contrast
        is_inversion_hour
    ], dtype=np.float64)

    return features, lag_hrs

class PhaseShiftCouplingModel:
    """Signed, Wind-Lagged Spatial Coupling AI Model mapping pairwise features to w_is in [-1, +1]."""
    def __init__(self, theta=None):
        self.theta = theta if theta is not None else np.array([0.6, 0.5, 0.7, 0.4, -0.8, -0.3, 0.1])

    def predict_weights(self, X_pairs):
        raw_scores = X_pairs @ self.theta
        weights = np.tanh(raw_scores)
        norm = np.sum(np.abs(weights))
        if norm > 1.0:
            weights = weights / norm
        return weights

    def predict_residual(self, target_meta, active_stations, wind_dir_deg, wind_speed_kmh, hour_of_day):
        if not active_stations:
            return 0.0
        X_list, res_list = [], []
        for st in active_stations:
            feat, lag_hrs = build_pair_features(
                target_meta, st["meta"], wind_dir_deg, wind_speed_kmh, hour_of_day
            )
            lagged_map = st.get("lagged_residuals", {})
            r_val = lagged_map.get(lag_hrs, lagged_map.get(0, 0.0))
            X_list.append(feat)
            res_list.append(r_val)

        X_pairs = np.vstack(X_list)
        weights = self.predict_weights(X_pairs)
        return float(np.dot(weights, np.array(res_list)))
