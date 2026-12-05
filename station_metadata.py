"""Explicit workbook station registry; no unverified coordinates are invented."""
from __future__ import annotations

from cpcb_excel_data import EXPECTED_STATION_FILES


# Names are the workbook labels supplied for this project. The workbook label
# alone does not establish an official CPCB/KSPCB station ID, operator,
# operational status, or verified coordinates. BTM Layout is intentionally
# included as a monitoring station, with verification fields left unresolved.
STATION_METADATA_SOURCE = (
    "CPCB reply before the National Green Tribunal, OA 1069/2024, "
    "Annexure-I (filed 20 January 2025)"
)
STATION_METADATA_SOURCE_URL = "https://www.greentribunal.gov.in/sites/default/files/news_updates/REPLY%20BY%20R-1%20CPCB%20IN%20OA%20NO.%201069%20of%202024%20News%20Item%20titled%20CSE%20report%20finds%20dangerous%20increase%20in%20ozone%20pollution%20across%20urban%20India.pdf"

STATION_REGISTRY = {
    "Bapuji Nagar": {
        "workbook": "Bapuji Nagar.xlsx", "official_station_id": "site_1553",
        "operator": "KSPCB", "latitude": None, "longitude": None,
        "operational_status": "not independently verified",
    },
    "BTM Layout": {
        "workbook": "BTM Layout.xlsx", "official_station_id": "site_162",
        "operator": "CPCB", "latitude": None, "longitude": None,
        "operational_status": "not independently verified",
    },
    "Hebbal": {
        "workbook": "Hebbal.xlsx", "official_station_id": "site_1554",
        "operator": "KSPCB", "latitude": None, "longitude": None,
        "operational_status": "not independently verified",
    },
    "Hombegowda Nagar": {
        "workbook": "Hombegowda Nagar.xlsx", "official_station_id": "site_1555",
        "operator": "KSPCB", "latitude": None, "longitude": None,
        "operational_status": "not independently verified",
    },
    "Jayanagar": {
        "workbook": "Jayanagar.xlsx", "official_station_id": "site_1556",
        "operator": "KSPCB", "latitude": None, "longitude": None,
        "operational_status": "not independently verified",
    },
    "Jigani": {
        "workbook": "Jigani.xlsx", "official_station_id": "site_5729",
        "operator": "KSPCB", "latitude": None, "longitude": None,
        "operational_status": "not independently verified",
    },
    "Peenya": {
        "workbook": "Peenya.xlsx", "official_station_id": "site_163",
        "operator": "CPCB", "latitude": None, "longitude": None,
        "operational_status": "not independently verified",
    },
    "Silk Board": {
        "workbook": "Silk Board.xlsx", "official_station_id": "site_1558",
        "operator": "KSPCB", "latitude": None, "longitude": None,
        "operational_status": "not independently verified",
    },
}
