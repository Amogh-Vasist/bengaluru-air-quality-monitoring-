"""Verified station identities and explicitly unresolved spatial metadata."""
from __future__ import annotations

STATION_METADATA_SOURCE = (
    "CPCB reply before the National Green Tribunal, OA 1069/2024, "
    "Annexure-I (filed 20 January 2025)"
)
STATION_METADATA_SOURCE_URL = "https://www.greentribunal.gov.in/sites/default/files/news_updates/REPLY%20BY%20R-1%20CPCB%20IN%20OA%20NO.%201069%20of%202024%20News%20Item%20titled%20CSE%20report%20finds%20dangerous%20increase%20in%20ozone%20pollution%20across%20urban%20India.pdf"

# Station IDs and operating agencies are taken from CPCB's Annexure-I list.
# Coordinates and current operating status are not established by that list,
# so they remain None / unverified until confirmed from authoritative records.
STATION_REGISTRY = {
    "Bapuji Nagar": {
        "workbook": "Bapuji Nagar.xlsx",
        "official_station_name": "Bapuji Nagar, Bengaluru",
        "official_station_id": "site_1553",
        "operator": "KSPCB",
        "latitude": None,
        "longitude": None,
        "operational_status": "not independently verified",
    },
    "BTM Layout": {
        "workbook": "BTM Layout.xlsx",
        "official_station_name": "BTM Layout, Bengaluru",
        "official_station_id": "site_162",
        "operator": "CPCB",
        "latitude": None,
        "longitude": None,
        "operational_status": "not independently verified",
    },
    "Hebbal": {
        "workbook": "Hebbal.xlsx",
        "official_station_name": "Hebbal, Bengaluru",
        "official_station_id": "site_1554",
        "operator": "KSPCB",
        "latitude": None,
        "longitude": None,
        "operational_status": "not independently verified",
    },
    "Hombegowda Nagar": {
        "workbook": "Hombegowda Nagar.xlsx",
        "official_station_name": "Hombegowda Nagar, Bengaluru",
        "official_station_id": "site_1555",
        "operator": "KSPCB",
        "latitude": None,
        "longitude": None,
        "operational_status": "not independently verified",
    },
    "Jayanagar": {
        "workbook": "Jayanagar.xlsx",
        "official_station_name": "Jayanagar 5th Block, Bengaluru",
        "official_station_id": "site_1556",
        "operator": "KSPCB",
        "latitude": None,
        "longitude": None,
        "operational_status": "not independently verified",
    },
    "Jigani": {
        "workbook": "Jigani.xlsx",
        "official_station_name": "Jigani, Bengaluru",
        "official_station_id": "site_5729",
        "operator": "KSPCB",
        "latitude": None,
        "longitude": None,
        "operational_status": "not independently verified",
    },
    "Peenya": {
        "workbook": "Peenya.xlsx",
        "official_station_name": "Peenya, Bengaluru",
        "official_station_id": "site_163",
        "operator": "CPCB",
        "latitude": None,
        "longitude": None,
        "operational_status": "not independently verified",
    },
    "Silk Board": {
        "workbook": "Silk Board.xlsx",
        "official_station_name": "Silk Board, Bengaluru",
        "official_station_id": "site_1558",
        "operator": "KSPCB",
        "latitude": None,
        "longitude": None,
        "operational_status": "not independently verified",
    },
}


def build_station_metadata_audit() -> list[dict]:
    """Return a UI-friendly audit without implying missing metadata is known."""
    return [
        {
            "Station": station,
            "Official station name": metadata["official_station_name"],
            "Workbook": metadata["workbook"],
            "Official station ID": metadata["official_station_id"] or "Not verified",
            "Operator": metadata["operator"] or "Not verified",
            "Latitude": metadata["latitude"],
            "Longitude": metadata["longitude"],
            "Operational status": metadata["operational_status"],
            "Metadata source": STATION_METADATA_SOURCE,
            "Metadata source URL": STATION_METADATA_SOURCE_URL,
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
