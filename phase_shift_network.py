"""Six-station spatial graph built only from supplied, attributed coordinates."""
from __future__ import annotations

from phase_shift import haversine_distance_and_bearing
from station_metadata import STATION_REGISTRY

# The project owner identified these six Government OGD station records as
# the initial coordinate set. Peenya's OGD candidate did not match the CPCB
# operator/station-ID record and Hombegowda was absent, so both are excluded.
SPATIAL_STATION_NAMES = (
    "Bapuji Nagar",
    "BTM Layout",
    "Hebbal",
    "Jayanagar",
    "Jigani",
    "Silk Board",
)


def build_six_station_network(registry=None):
    """Return station nodes and directed pair geometry; no wind assumptions."""
    registry = STATION_REGISTRY if registry is None else registry
    nodes = {}
    for name in SPATIAL_STATION_NAMES:
        if name not in registry:
            raise ValueError(f"Missing station metadata: {name}")
        meta = registry[name]
        lat, lon = meta.get("latitude"), meta.get("longitude")
        if lat is None or lon is None:
            raise ValueError(f"{name} has no supplied coordinates.")
        if not meta.get("coordinate_source_url"):
            raise ValueError(f"{name} has no coordinate provenance.")
        nodes[name] = {
            "latitude": float(lat),
            "longitude": float(lon),
            "coordinate_source": meta.get("coordinate_source"),
            "coordinate_source_url": meta.get("coordinate_source_url"),
            "official_station_id": meta.get("official_station_id"),
        }

    pairs = []
    for source_name, source in nodes.items():
        for target_name, target in nodes.items():
            if source_name == target_name:
                continue
            distance, bearing = haversine_distance_and_bearing(
                source["latitude"], source["longitude"],
                target["latitude"], target["longitude"],
            )
            pairs.append({
                "source": source_name,
                "target": target_name,
                "distance_km": distance,
                "bearing_source_to_target_deg": bearing,
            })
    return {"stations": nodes, "directed_pairs": pairs}


if __name__ == "__main__":
    graph = build_six_station_network()
    print(f"Stations: {len(graph['stations'])}; directed pairs: {len(graph['directed_pairs'])}")
