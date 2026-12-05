"""Read-only structural audit of CPCB Excel exports.

This module reports workbook metadata and observable timestamp/header facts.
It deliberately does not infer the source timezone, sampling method, or whether
pollutant values are instantaneous, hourly, or already-running averages.
"""
from __future__ import annotations

from pathlib import Path
import re

import pandas as pd
from openpyxl import load_workbook

from cpcb_excel_data import EXPECTED_STATION_FILES, POLLUTANT_ALIASES, _is_pollutant_header


def _normalise(value) -> str:
    text = str(value).strip().lower()
    text = text.replace("µ", "u").replace("μ", "u")
    text = re.sub(r"[^a-z0-9.]+", " ", text)
    return " ".join(text.split())


def _find_header_context(worksheet):
    """Return the first plausible date + CPCB pollutant header row."""
    for row_number, row in enumerate(
        worksheet.iter_rows(
            min_row=1, max_row=min(worksheet.max_row or 1, 50), values_only=True
        ),
        start=1,
    ):
        labels = [_normalise(value) for value in row]
        has_date = any(
            label in {"date", "datetime", "date time", "timestamp", "to date", "end time"}
            or label.startswith("date ")
            or label.startswith("to date")
            for label in labels
        )
        pollutant_labels = [
            str(value).strip()
            for value, label in zip(row, labels)
            if any(_is_pollutant_header(label, pollutant) for pollutant in POLLUTANT_ALIASES)
        ]
        if has_date and pollutant_labels:
            return row_number, pollutant_labels
    return None, []


def _timestamp_spacing(observations: pd.DataFrame, station: str) -> tuple[str, int]:
    if observations is None or observations.empty or "timestamp" not in observations:
        return "No parsed timestamps", 0
    subset = observations.loc[
        observations["station"] == station, "timestamp"
    ]
    timestamps = pd.to_datetime(subset, errors="coerce").dropna().drop_duplicates()
    if len(timestamps) < 2:
        return "Insufficient timestamps", 0
    try:
        deltas = timestamps.sort_values().diff().dropna()
        if deltas.empty:
            return "Insufficient timestamps", 0
        counts = deltas.value_counts()
        return str(counts.index[0]), int(counts.iloc[0])
    except (TypeError, ValueError):
        return "Mixed or incomparable timestamp values", 0


def _timestamp_timezone_note(observations: pd.DataFrame, station: str) -> str:
    if observations is None or observations.empty or "timestamp" not in observations:
        return "Not available"
    subset = observations.loc[
        observations["station"] == station, "timestamp"
    ].dropna()
    if subset.empty:
        return "Not available"
    timezone_values = set()
    for value in subset:
        timezone_values.add(str(getattr(value, "tzinfo", None)))
    if timezone_values == {"None"}:
        return "Naive timestamps; timezone is not encoded"
    if len(timezone_values) == 1:
        return f"Timezone-aware values: {next(iter(timezone_values))}"
    return "Mixed timezone representations; manual review required"


def _property_text(value) -> str:
    if value is None:
        return "Not set"
    if hasattr(value, "isoformat"):
        return value.isoformat()
    text = str(value).strip()
    return text if text else "Not set"


def build_cpcb_workbook_audit(
    root=None,
    *,
    observations: pd.DataFrame | None = None,
    expected_files: dict[str, str] | None = None,
) -> pd.DataFrame:
    """Summarise file metadata, sheets, headers and observed timestamp spacing.

    Timestamp spacing is calculated from the parser's successfully parsed
    observations. It is not proof of the instrument sampling interval or the
    averaging window represented by a pollutant value.
    """
    root = Path(root) if root is not None else Path(__file__).resolve().parent
    expected_files = expected_files or EXPECTED_STATION_FILES
    rows = []

    for station, filename in expected_files.items():
        path = root / filename
        base = {
            "Station": station,
            "Workbook": filename,
            "File size (bytes)": path.stat().st_size if path.is_file() else None,
        }
        if not path.is_file():
            rows.append({
                **base,
                "Inspection status": "Missing",
                "Sheet names": "—",
                "Hidden sheets": "—",
                "Header row(s)": "—",
                "CPCB pollutant header labels": "—",
                "Header unit text": "Not stated",
                "Most common observed timestamp spacing": "No parsed timestamps",
                "Spacing occurrences": 0,
                "Timestamp timezone evidence": "Not available",
                "Creator": "Not available",
                "Created": "Not available",
                "Modified": "Not available",
                "Formula cells": 0,
                "Value semantics": "Not inferable from workbook structure alone",
            })
            continue

        try:
            workbook = load_workbook(path, read_only=True, data_only=False)
            properties = workbook.properties
            sheet_names = list(workbook.sheetnames)
            hidden_sheets = [
                sheet.title for sheet in workbook.worksheets
                if sheet.sheet_state != "visible"
            ]
            header_rows = []
            pm_headers = []
            formula_count = 0
            unit_text = []
            for worksheet in workbook.worksheets:
                header_row, labels = _find_header_context(worksheet)
                if header_row is not None:
                    header_rows.append(f"{worksheet.title}: row {header_row}")
                    pm_headers.extend(f"{worksheet.title}: {label}" for label in labels)
                    context_start = max(1, header_row - 2)
                    context_end = min(worksheet.max_row or header_row, header_row + 1)
                    for context_row in worksheet.iter_rows(
                        min_row=context_start, max_row=context_end, values_only=True
                    ):
                        for value in context_row:
                            if value is None:
                                continue
                            text = str(value).strip()
                            lowered = text.lower().replace("µ", "u").replace("μ", "u")
                            if any(token in lowered for token in ("ug/m3", "ug m-3", "mg/m3", "mg m-3")):
                                unit_text.append(text)
                for row in worksheet.iter_rows():
                    formula_count += sum(
                        1 for cell in row if cell.data_type == "f"
                    )
            workbook.close()

            spacing, spacing_count = _timestamp_spacing(observations, station)
            timezone_note = _timestamp_timezone_note(observations, station)
            rows.append({
                **base,
                "Inspection status": "Inspected",
                "Sheet names": ", ".join(sheet_names) if sheet_names else "—",
                "Hidden sheets": ", ".join(hidden_sheets) if hidden_sheets else "None",
                "Header row(s)": "; ".join(header_rows) if header_rows else "No recognised CPCB pollutant/date header",
                "CPCB pollutant header labels": "; ".join(pm_headers) if pm_headers else "Not found",
                "Header unit text": "; ".join(sorted(set(unit_text))) if unit_text else "Not stated in nearby header cells",
                "Most common observed timestamp spacing": spacing,
                "Spacing occurrences": spacing_count,
                "Timestamp timezone evidence": timezone_note,
                "Creator": _property_text(properties.creator),
                "Created": _property_text(properties.created),
                "Modified": _property_text(properties.modified),
                "Formula cells": formula_count,
                "Value semantics": "Not inferable from workbook structure alone",
            })
        except Exception as exc:
            rows.append({
                **base,
                "Inspection status": f"Inspection error: {type(exc).__name__}",
                "Sheet names": "Unavailable",
                "Hidden sheets": "Unavailable",
                "Header row(s)": "Unavailable",
                "CPCB pollutant header labels": "Unavailable",
                "Header unit text": "Unavailable",
                "Most common observed timestamp spacing": "Unavailable",
                "Spacing occurrences": 0,
                "Timestamp timezone evidence": "Unavailable",
                "Creator": "Unavailable",
                "Created": "Unavailable",
                "Modified": "Unavailable",
                "Formula cells": 0,
                "Value semantics": "Not inferable from workbook structure alone",
            })

    return pd.DataFrame(rows)
