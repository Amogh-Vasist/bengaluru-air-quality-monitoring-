"""Fetch GeoJSON for Bengaluru's mapped OSM road network.

Road geometry is a display/selection layer only; it carries no pollution data.
"""
from __future__ import annotations

import math

import requests

OVERPASS_ENDPOINTS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)

BENGALURU_OSM_RELATION_ID = 7902476
BENGALURU_OVERPASS_AREA_ID = 3_607_902_476

MAJOR_HIGHWAY_FILTER = '["highway"~"^(motorway|trunk|primary|secondary|tertiary)$"]'


def _queries(include_local_roads: bool = False) -> tuple[str, ...]:
    """Build small-by-default queries; local streets are an explicit opt-in."""
    highway_filter = "" if include_local_roads else MAJOR_HIGHWAY_FILTER
    return (
        f"""
        [out:json][timeout:45];
        way{highway_filter}(area:{BENGALURU_OVERPASS_AREA_ID});
        out tags geom;
        """,
        f"""
        [out:json][timeout:45];
        rel({BENGALURU_OSM_RELATION_ID});
        map_to_area->.city;
        way{highway_filter}(area.city);
        out tags geom;
        """,
    )


OVERPASS_QUERIES = _queries()


def _features_from_overpass(payload: dict) -> list[dict]:
    """Convert Overpass highway ways into GeoJSON line features."""
    features = []
    seen_ids = set()
    for element in payload.get("elements", []):
        if element.get("type") != "way" or element.get("id") in seen_ids:
            continue
        geometry = element.get("geometry") or []
        coordinates = [
            [point["lon"], point["lat"]]
            for point in geometry
            if "lon" in point and "lat" in point
        ]
        if len(coordinates) < 2:
            continue

        tags = element.get("tags") or {}
        road_name = (
            tags.get("name")
            or tags.get("name:en")
            or tags.get("official_name")
            or "Unnamed road"
        )
        highway = tags.get("highway", "road")
        longitudes = [point[0] for point in coordinates]
        latitudes = [point[1] for point in coordinates]
        features.append(
            {
                "type": "Feature",
                "bbox": [
                    min(longitudes), min(latitudes),
                    max(longitudes), max(latitudes),
                ],
                "id": f"osm-way-{element['id']}",
                "geometry": {"type": "LineString", "coordinates": coordinates},
                "properties": {
                    "osm_id": str(element["id"]),
                    "road_name": str(road_name),
                    "road_type": str(highway).replace("_", " ").title(),
                    "road_ref": str(tags.get("ref", "Not tagged")),
                    "forecast_status": "Not available yet — AI layer is the next phase",
                },
            }
        )
        seen_ids.add(element["id"])
    return features


def fetch_bengaluru_roads(include_local_roads: bool = False) -> dict:
    """Fetch major roads by default, with bounded request times and fallbacks.

    Each endpoint gets a short timeout. A failed Overpass service must not hold
    the dashboard for several minutes or block CPCB data from rendering.
    """
    errors = []
    for query_index, query in enumerate(_queries(include_local_roads), start=1):
        for endpoint in OVERPASS_ENDPOINTS:
            try:
                response = requests.post(
                    endpoint,
                    data={"data": query},
                    headers={"User-Agent": "BengaluruAirQualityMonitor/1.0"},
                    timeout=(5, 15),
                )
                response.raise_for_status()
                try:
                    payload = response.json()
                except ValueError as exc:
                    excerpt = (getattr(response, "text", "") or "")[:160].replace("\\n", " ")
                    raise ValueError(f"non-JSON response ({excerpt!r})") from exc
                features = _features_from_overpass(payload)
                if features:
                    return {"type": "FeatureCollection", "features": features}
                errors.append(
                    f"{endpoint} (query {query_index}): no highway ways returned"
                )
            except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
                errors.append(f"{endpoint} (query {query_index}): {exc}")

    raise RuntimeError(
        "OpenStreetMap road data is temporarily unavailable. "
        "The CPCB station dashboard can still be used. "
        + " | ".join(errors)
    )


def _point_segment_distance_m(lat: float, lon: float, a: list, b: list) -> float:
    """Approximate local point-to-segment distance in metres."""
    scale_x = 111_320.0 * math.cos(math.radians(lat))
    scale_y = 110_540.0
    px, py = lon * scale_x, lat * scale_y
    ax, ay = a[0] * scale_x, a[1] * scale_y
    bx, by = b[0] * scale_x, b[1] * scale_y
    dx, dy = bx - ax, by - ay
    length_sq = dx * dx + dy * dy
    if length_sq == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length_sq))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def nearest_road_to_point(
    road_data: dict,
    latitude: float,
    longitude: float,
    max_distance_m: float = 45.0,
) -> dict | None:
    """Resolve a map click to the nearest road segment within a safe tolerance."""
    lat_margin = max_distance_m / 110_540.0
    lon_margin = max_distance_m / (
        111_320.0 * max(math.cos(math.radians(latitude)), 0.2)
    )
    best_feature = None
    best_distance = float("inf")
    for feature in road_data.get("features", []):
        coords = feature.get("geometry", {}).get("coordinates", [])
        if len(coords) < 2:
            continue
        bounds = feature.get("bbox")
        if bounds and len(bounds) == 4:
            min_lon, min_lat, max_lon, max_lat = bounds
        else:
            min_lon = min(point[0] for point in coords)
            max_lon = max(point[0] for point in coords)
            min_lat = min(point[1] for point in coords)
            max_lat = max(point[1] for point in coords)
        if (
            longitude < min_lon - lon_margin
            or longitude > max_lon + lon_margin
            or latitude < min_lat - lat_margin
            or latitude > max_lat + lat_margin
        ):
            continue
        for start, end in zip(coords, coords[1:]):
            distance = _point_segment_distance_m(latitude, longitude, start, end)
            if distance < best_distance:
                best_distance = distance
                best_feature = feature
    if best_feature is None or best_distance > max_distance_m:
        return None
    return {"feature": best_feature, "distance_m": best_distance}
