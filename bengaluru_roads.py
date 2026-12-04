"""Reverse-geocode clicked OpenStreetMap locations into road identities.

The interactive map itself is rendered from standard OSM tiles. This module
uses Nominatim only after a user clicks the map; it never downloads the road
network from Overpass and never supplies air-quality measurements.
"""
from __future__ import annotations

import threading
import time

import requests

NOMINATIM_REVERSE_URL = "https://nominatim.openstreetmap.org/reverse"
USER_AGENT = "BengaluruAirQualityMonitor/1.0 (+https://github.com/Amogh-Vasist/bengaluru-air-quality-monitoring-)"
_REQUEST_LOCK = threading.Lock()
_LAST_REQUEST_AT = 0.0


def identify_road_at_point(latitude: float, longitude: float) -> dict:
    """Return the OSM feature/address nearest a clicked map coordinate.

    Nominatim reverse geocoding returns the closest suitable mapped OSM object,
    not a guaranteed exact road-line hit. The caller must not interpret an
    address/building result as a road unless is_road is true.
    """
    latitude = float(latitude)
    longitude = float(longitude)
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise ValueError("Map coordinates are outside valid latitude/longitude ranges.")

    global _LAST_REQUEST_AT
    try:
        # Respect the public Nominatim service policy: no more than one
        # request per second from this application process.
        with _REQUEST_LOCK:
            wait_seconds = 1.0 - (time.monotonic() - _LAST_REQUEST_AT)
            if wait_seconds > 0:
                time.sleep(wait_seconds)
            _LAST_REQUEST_AT = time.monotonic()
            response = requests.get(
                NOMINATIM_REVERSE_URL,
                params={
                    "format": "jsonv2",
                    "lat": latitude,
                    "lon": longitude,
                    "zoom": 18,
                    "addressdetails": 1,
                },
                headers={"User-Agent": USER_AGENT},
                timeout=(5, 10),
            )
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise RuntimeError(
            "OpenStreetMap location lookup is temporarily unavailable. "
            "The CPCB station dashboard remains available."
        ) from exc

    if not isinstance(payload, dict) or not payload.get("display_name"):
        raise RuntimeError("OpenStreetMap could not identify a mapped feature at this point.")

    address = payload.get("address") or {}
    road_keys = (
        "road", "pedestrian", "residential", "highway", "path",
        "footway", "cycleway", "service", "living_street",
    )
    road_name = next((address.get(key) for key in road_keys if address.get(key)), None)
    category = payload.get("category", payload.get("class", ""))
    feature_type = payload.get("type", "")
    if not road_name and category == "highway":
        road_name = payload.get("name")
    is_road = bool(road_name)

    return {
        "road_name": road_name or "No named road identified at this point",
        "is_road": is_road,
        "display_name": payload.get("display_name", ""),
        "osm_type": payload.get("osm_type", ""),
        "osm_id": str(payload.get("osm_id", "")),
        "category": category,
        "feature_type": feature_type,
        "latitude": latitude,
        "longitude": longitude,
    }
