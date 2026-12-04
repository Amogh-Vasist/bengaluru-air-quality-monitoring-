"""Read-only inspection helpers for the CPCB historical Excel workbooks.

This module deliberately audits workbook structure before assigning pollutant
columns or feeding observations to a forecasting model. It never imputes data.
"""
from pathlib import Path

import pandas as pd


EXPECTED_STATION_FILES = {
    "Bapuji Nagar": "Bapuji Nagar.xlsx",
    "BTM Layout": "BTM Layout.xlsx",
    "Hebbal": "Hebbal.xlsx",
    "Hombegowda Nagar": "Hombegowda Nagar.xlsx",
    "Jayanagar": "Jayanagar.xlsx",
    "Jigani": "Jigani.xlsx",
    "Peenya": "Peenya.xlsx",
    "Silk Board": "Silk Board.xlsx",
}


def inspect_cpcb_workbooks(root=None):
    """Return workbook inventory, sheet previews, and missing-file names.

    Previews are read without assuming that the first row is the header.
    This makes the function useful for CPCB exports with title/metadata rows.
    """
    root = Path(root) if root is not None else Path(__file__).resolve().parent
    inventory = []
    previews = {}
    missing = []

    for station, filename in EXPECTED_STATION_FILES.items():
        path = root / filename
        if not path.is_file():
            missing.append(filename)
            continue

        try:
            workbook = pd.ExcelFile(path, engine="openpyxl")
            for sheet_name in workbook.sheet_names:
                preview = pd.read_excel(
                    workbook,
                    sheet_name=sheet_name,
                    header=None,
                    nrows=12,
                    dtype=object,
                )
                previews[(station, sheet_name)] = preview
                inventory.append(
                    {
                        "Station": station,
                        "File": filename,
                        "Worksheet": sheet_name,
                        "Preview rows": len(preview),
                        "Preview columns": preview.shape[1],
                        "Status": "Readable",
                    }
                )
        except Exception as exc:
            inventory.append(
                {
                    "Station": station,
                    "File": filename,
                    "Worksheet": "—",
                    "Preview rows": 0,
                    "Preview columns": 0,
                    "Status": f"Read error: {type(exc).__name__}",
                }
            )

    return pd.DataFrame(inventory), previews, missing
