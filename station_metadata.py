"""Verified station identities and explicitly sourced spatial metadata."""
from __future__ import annotations

STATION_METADATA_SOURCE = (
    "CPCB reply before the National Green Tribunal, OA 1069/2024, "
    "Annexure-I (filed 20 January 2025)"
)
STATION_METADATA_SOURCE_URL = "https://www.greentribunal.gov.in/sites/default/files/news_updates/REPLY%20BY%20R-1%20CPCB%20IN%20OA%20NO.%201069%20of%202024%20News%20Item%20titled%20CSE%20report%20finds%20dangerous%20increase%20in%20ozone%20pollution%20across%20urban%20India.pdf"

# Government OGD visualization supplied for this project. These coordinates
# are government-published station-location records, but are not represented
# as coordinates from the CPCB NGT station-ID annexure.
COORDINATE_METADATA_SOURCE = "Government of India OGD visualization supplied by project owner"
COORDINATE_METADATA_SOURCE_URL = "https://visualize.data.gov.in/?inst=3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69"

STATION_REGISTRY = {
    "Bapuji Nagar": {
        "workbook": "Bapuji Nagar.xlsx",
        "official_station_name": "Bapuji Nagar, Bengaluru",
        "official_station_id": "site_1553",
        "operator": "KSPCB",
        "latitude": 12.951913,
        "longitude": 77.539784,
        "coordinate_source": COORDINATE_METADATA_SOURCE,
        "coordinate_source_url": COORDINATE_METADATA_SOURCE_URL,
        "operational_status": "not independently verified",
    },
    "BTM Layout": {
        "workbook": "BTM Layout.xlsx",
        "official_station_name": "BTM Layout, Bengaluru",
        "official_station_id": "site_162",
        "operator": "CPCB",
        "latitude": 12.9135218,
        "longitude": 77.5950804,
        "coordinate_source": COORDINATE_METADATA_SOURCE,
        "coordinate_source_url": COORDINATE_METADATA_SOURCE_URL,
        "operational_status": "not independently verified",
    },
    "Hebbal": {
        "workbook": "Hebbal.xlsx",
        "official_station_name": "Hebbal, Bengaluru",
        "official_station_id": "site_1554",
        "operator": "KSPCB",
        "latitude": 13.029152,
        "longitude": 77.585901,
        "coordinate_source": COORDINATE_METADATA_SOURCE,
        "coordinate_source_url": COORDINATE_METADATA_SOURCE_URL,
        "operational_status": "not independently verified",
    },
    "Hombegowda Nagar": {
        "workbook": "Hombegowda Nagar.xlsx",
        "official_station_name": "Hombegowda Nagar, Bengaluru",
        "official_station_id": "site_1555",
        "operator": "KSPCB",
        "latitude": None,
        "longitude": None,
        "coordinate_source": None,
        "coordinate_source_url": None,
        "operational_status": "not independently verified",
    },
    "Jayanagar": {
        "workbook": "Jayanagar.xlsx",
        "official_station_name": "Jayanagar 5th Block, Bengaluru",
        "official_station_id": "site_1556",
        "operator": "KSPCB",
        "latitude": 12.920984,
        "longitude": 77.584908,
        "coordinate_source": COORDINATE_METADATA_SOURCE,
        "coordinate_source_url": COORDINATE_METADATA_SOURCE_URL,
        "operational_status": "not independently verified",
    },
    "Jigani": {
        "workbook": "Jigani.xlsx",
        "official_station_name": "Jigani, Bengaluru",
        "official_station_id": "site_5729",
        "operator": "KSPCB",
        "latitude": 12.7816279,
        "longitude": 77.6299145,
        "coordinate_source": COORDINATE_METADATA_SOURCE,
        "coordinate_source_url": COORDINATE_METADATA_SOURCE_URL,
        "operational_status": "not independently verified",
    },
    "Peenya": {
        "workbook": "Peenya.xlsx",
        "official_station_name": "Peenya, Bengaluru",
        "official_station_id": "site_163",
        "operator": "CPCB",
        "latitude": None,
        "longitude": None,
        "coordinate_source": None,
        "coordinate_source_url": None,
        "operational_status": "not independently verified",
    },
    "Silk Board": {
        "workbook": "Silk Board.xlsx",
        "official_station_name": "Silk Board, Bengaluru",
        "official_station_id": "site_1558",
        "operator": "KSPCB",
        "latitude": 12.917348,
        "longitude": 77.622813,
        "coordinate_source": COORDINATE_METADATA_SOURCE,
        "coordinate_source_url": COORDINATE_METADATA_SOURCE_URL,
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
            "Coordinate source": metadata.get("coordinate_source") or "Not supplied",
            "Coordinate source URL": metadata.get("coordinate_source_url"),
            "Operational status": metadata["operational_status"],
            "Metadata source": STATION_METADATA_SOURCE,
            "Metadata source URL": STATION_METADATA_SOURCE_URL,
            "Spatial modelling": (
                "Coordinates supplied; identity/source review pending"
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
            issues.append(f"{station}: coordinates are not supplied")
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
        if not metadata.get("coordinate_source_url"):
            issues.append(f"{station}: coordinate provenance is missing")
    return issues
