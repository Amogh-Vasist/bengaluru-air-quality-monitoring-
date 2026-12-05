"""Explicit workbook station registry; no unverified coordinates are invented."""
from __future__ import annotations

from cpcb_excel_data import EXPECTED_STATION_FILES


# Names are the workbook labels supplied for this project. The workbook label
# alone does not establish an official CPCB/KSPCB station ID, operator,
# operational status, or verified coordinates. BTM Layout is intentionally
# included as a monitoring station, with verification fields left unresolved.
STATION_REGISTRY = {
    station: {
        "workbook": filename,
        "station_name_source": "repository workbook filename",
        "official_station_id": None,
        "operator": None,
        "latitude": None,
        "longitude": None,
        "operational_status": "not independently verified",
        "spatial_ready": False,
    }
    for station, filename in EXPECTED_STATION_FILES.items()
}


def build_station_metadata_audit() -> list[dict]:
    """Return a UI-friendly audit without implying missing metadata is known."""
    return [
        {
            "Station": station,
            "Workbook": metadata["workbook"],
            "Official station ID": metadata["official_station_id"] or "Not verified",
            "Operator": metadata["operator"] or "Not verified",
            "Latitude": metadata["latitude"],
            "Longitude": metadata["longitude"],
            "Operational status": metadata["operational_status"],
            "Spatial modelling": (
                "Ready"
                if (
                    metadata.get("official_station_id")
                    and metadata.get("latitude") is not None
                    and metadata.get("longitude") is not None
                )
                else "Blocked: verify station ID and coordinates"
            ),
        }
        for station, metadata in STATION_REGISTRY.items()
    ]


def validate_station_metadata(registry=None) -> list[str]:
    """List unresolved or invalid metadata needed for spatial modelling."""
    registry = STATION_REGISTRY if registry is None else registry
    issues = []
    for station, metadata in registry.items():
        latitude = metadata.get("latitude")
        longitude = metadata.get("longitude")
        if latitude is None or longitude is None:
            issues.append(f"{station}: official coordinates are not verified")
            continue
        try:
            latitude = float(latitude)
            longitude = float(longitude)
        except (TypeError, ValueError):
            issues.append(f"{station}: coordinates must be numeric")
            continue
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            issues.append(f"{station}: coordinates are outside valid ranges")
        if not metadata.get("official_station_id"):
            issues.append(f"{station}: official station ID is not verified")
    return issues
