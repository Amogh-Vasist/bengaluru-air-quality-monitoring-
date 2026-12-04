"""Fetch and renderable GeoJSON for Bengaluru's mapped OSM road network.

Road geometry is used only as a spatial index/display layer. It is not an
air-quality measurement source and carries no pollution values.
"""
from __future__ import annotations

import math

import requests

OVERPASS_ENDPOINTS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)

# Relation 7902476 is Bengaluru's mapped boundary. Overpass assigns area IDs
# by adding 3,600,000,000 to the OSM relation ID. Query that area directly:
# this avoids depending on map_to_area conversion during every app load.
BENGALURU_OSM_RELATION_ID = 7902476
BENGALURU_OVERPASS_AREA_ID = 3_607_902_476

OVERPASS_QUERIES = (
    f"""
    [out:json][timeout:180];
    way["highway"](area:{BENGALURU_OVERPASS_AREA_ID});
    out tags geom;
    """,
    # Fallback if the generated Overpass area is temporarily unavailable.
    """
    [out:json][timeout:180];
    rel(7902476);
    map_to_area->.city;
    way["highway"](area.city);
    out tags geom;
    """,
    # Last-resort name lookup, without assuming a specific admin_level.
    """
    [out:json][timeout:180];
    area["name"~"^(Bengaluru|Bangalore|Bruhat Bengaluru Mahanagara Palike)$"]
         ["boundary"="administrative"]->.city;
    way["highway"](area.city);
    out tags geom;
    """,
)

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


def fetch_bengaluru_roads() -> dict:
    """Return road ways as a GeoJSON FeatureCollection.

    Try the known Bengaluru relation first, then a name-based compatibility
    query. A valid but empty Overpass response is not treated as a successful
    load; the next query/endpoint is attempted.
    """
    errors = []
    for query_index, query in enumerate(OVERPASS_QUERIES, start=1):
        for endpoint in OVERPASS_ENDPOINTS:
            try:
                response = requests.post(
                    endpoint,
                    data={"data": query},
                    headers={"User-Agent": "BengaluruAirQualityMonitor/1.0"},
                    timeout=(20, 240),
                )
                response.raise_for_status()
                payload = response.json()
                features = _features_from_overpass(payload)
                if features:
                    return {"type": "FeatureCollection", "features": features}
                errors.append(
                    f"{endpoint} (boundary query {query_index}): "
                    "the query returned no highway ways"
                )
            except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
                errors.append(
                    f"{endpoint} (boundary query {query_index}): {exc}"
                )

    raise RuntimeError(
        "OpenStreetMap did not return road ways for the Bengaluru boundary "
        "(OSM relation 7902476 / area 3607902476, with fallbacks). "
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
