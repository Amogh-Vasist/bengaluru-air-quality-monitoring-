"""Fetch and renderable GeoJSON for Bengaluru's mapped OSM road network.

Road geometry is used only as a spatial index/display layer. It is not an
air-quality measurement source and carries no pollution values.
"""
from __future__ import annotations

import requests

OVERPASS_ENDPOINTS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)

OVERPASS_QUERY = """
[out:json][timeout:180];
(
  area["name"~"^(Bengaluru|Bangalore|Bruhat Bengaluru Mahanagara Palike)$"]
       ["boundary"="administrative"]["admin_level"~"^(6|8)$"]->.city;
  way["highway"](area.city);
);
out tags geom;
"""


def fetch_bengaluru_roads() -> dict:
    """Return road ways as a GeoJSON FeatureCollection."""
    errors = []
    payload = None
    for endpoint in OVERPASS_ENDPOINTS:
        try:
            response = requests.post(
                endpoint,
                data={"data": OVERPASS_QUERY},
                headers={"User-Agent": "BengaluruAirQualityMonitor/1.0"},
                timeout=(20, 240),
            )
            response.raise_for_status()
            payload = response.json()
            break
        except (requests.RequestException, ValueError) as exc:
            errors.append(f"{endpoint}: {exc}")

    if payload is None:
        raise RuntimeError(
            "Could not retrieve the Bengaluru road network from OpenStreetMap "
            "Overpass services. " + " | ".join(errors)
        )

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
        features.append(
            {
                "type": "Feature",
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

    if not features:
        raise RuntimeError(
            "OpenStreetMap returned no road ways for the Bengaluru boundary. "
            "The boundary query may need adjustment."
        )

    return {"type": "FeatureCollection", "features": features}
