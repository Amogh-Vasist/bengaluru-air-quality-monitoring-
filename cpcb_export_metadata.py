"""Evidence-backed validation for CPCB workbook export metadata.

A completed metadata form is not itself proof. This validator requires explicit
source-document references and a reviewed status before the CPCB experiment
runner accepts the recorded semantics.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class CPCBMetadataError(ValueError):
    """Raised when CPCB export metadata is missing or not evidence-backed."""


def _text(value, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise CPCBMetadataError(f"{field} must be a non-empty string.")
    cleaned = value.strip()
    if cleaned.lower() in {"unknown", "not known", "unverified", "tbd", "n/a", "null"}:
        raise CPCBMetadataError(f"{field} is unresolved: {cleaned!r}.")
    return cleaned


def _evidence(section: dict, field: str) -> tuple[str, str]:
    if not isinstance(section, dict):
        raise CPCBMetadataError(f"{field} evidence section must be an object.")
    location = _text(section.get("evidence_page_or_section"), f"{field}.evidence_page_or_section")
    summary = _text(section.get("evidence_excerpt_or_summary"), f"{field}.evidence_excerpt_or_summary")
    return location, summary


def validate_cpcb_export_metadata(metadata: dict) -> dict:
    """Validate the reviewed CPCB metadata record and return a safe manifest view."""
    if not isinstance(metadata, dict):
        raise CPCBMetadataError("Metadata root must be a JSON object.")
    if str(metadata.get("source", "")).strip().upper() != "CPCB":
        raise CPCBMetadataError("Only CPCB source metadata is accepted.")

    export = metadata.get("export")
    timestamps = metadata.get("timestamps")
    aggregation = metadata.get("aggregation")
    pollutants = metadata.get("pollutants")
    review = metadata.get("review")
    for name, value in (
        ("export", export), ("timestamps", timestamps),
        ("aggregation", aggregation), ("pollutants", pollutants),
        ("review", review),
    ):
        if not isinstance(value, dict):
            raise CPCBMetadataError(f"{name} must be a JSON object.")

    if str(review.get("status", "")).strip().lower() != "verified":
        raise CPCBMetadataError("review.status must be 'verified'; experiment remains blocked.")
    reviewer = _text(review.get("reviewed_by"), "review.reviewed_by")
    reviewed_date = _text(review.get("reviewed_date"), "review.reviewed_date")
    try:
        date.fromisoformat(reviewed_date)
    except ValueError as exc:
        raise CPCBMetadataError("review.reviewed_date must use YYYY-MM-DD.") from exc

    document_title = _text(export.get("document_title"), "export.document_title")
    document_version = _text(
        export.get("document_version_or_date"), "export.document_version_or_date"
    )
    document_reference = _text(
        export.get("document_url_or_filename"), "export.document_url_or_filename"
    )

    timezone = _text(timestamps.get("timezone"), "timestamps.timezone")
    try:
        ZoneInfo(timezone)
    except ZoneInfoNotFoundError as exc:
        raise CPCBMetadataError(
            f"timestamps.timezone is not a recognised IANA timezone: {timezone!r}."
        ) from exc
    interval_convention = _text(
        timestamps.get("interval_label_convention"), "timestamps.interval_label_convention"
    )
    timestamp_evidence = _evidence(timestamps, "timestamps")

    cadence = _text(aggregation.get("source_record_cadence"), "aggregation.source_record_cadence")
    hourly_method = _text(
        aggregation.get("hourly_aggregation_method"), "aggregation.hourly_aggregation_method"
    )
    partial_hours = _text(
        aggregation.get("partial_hour_handling"), "aggregation.partial_hour_handling"
    )
    aggregation_evidence = _evidence(aggregation, "aggregation")

    pollutant_details = {}
    for pollutant in ("PM2.5", "PM10", "NO2", "SO2", "CO", "O3", "NH3", "Pb"):
        details = pollutants.get(pollutant)
        if not isinstance(details, dict):
            raise CPCBMetadataError(f"pollutants.{pollutant} must be a JSON object.")
        unit = _text(details.get("unit"), f"pollutants.{pollutant}.unit")
        semantics = _text(
            details.get("value_semantics"), f"pollutants.{pollutant}.value_semantics"
        )
        window = _text(
            details.get("averaging_window"), f"pollutants.{pollutant}.averaging_window"
        )
        evidence_location, evidence_summary = _evidence(
            details, f"pollutants.{pollutant}"
        )
        pollutant_details[pollutant] = {
            "unit": unit,
            "value_semantics": semantics,
            "averaging_window": window,
            "evidence_page_or_section": evidence_location,
            "evidence_excerpt_or_summary": evidence_summary,
        }

    workbooks = metadata.get("workbooks")
    if not isinstance(workbooks, list) or not workbooks or any(
        not isinstance(item, str) or not item.strip() for item in workbooks
    ):
        raise CPCBMetadataError("workbooks must list the CPCB Excel files covered by this record.")

    return {
        "source_timezone": timezone,
        "hourly_aggregation": (
            f"Source cadence: {cadence}; hourly aggregation: {hourly_method}; "
            f"partial-hour handling: {partial_hours}"
        ),
        "value_semantics": "; ".join(
            f"{name}: {details['value_semantics']} (window: {details['averaging_window']})"
            for name, details in pollutant_details.items()
        ),
        "input_files": sorted(item.strip() for item in workbooks),
        "metadata_evidence": {
            "source": "CPCB",
            "document_title": document_title,
            "document_version_or_date": document_version,
            "document_url_or_filename": document_reference,
            "timestamp_timezone": timezone,
            "interval_label_convention": interval_convention,
            "timestamp_evidence": {
                "page_or_section": timestamp_evidence[0],
                "summary": timestamp_evidence[1],
            },
            "aggregation_evidence": {
                "page_or_section": aggregation_evidence[0],
                "summary": aggregation_evidence[1],
            },
            "pollutants": pollutant_details,
            "review": {
                "status": "verified",
                "reviewed_by": reviewer,
                "reviewed_date": reviewed_date,
            },
        },
    }


def load_verified_cpcb_metadata(path: str | Path) -> dict:
    """Load and validate a reviewed JSON metadata file."""
    metadata_path = Path(path)
    if not metadata_path.is_file():
        raise CPCBMetadataError(
            f"Metadata file not found: {metadata_path}. Copy "
            "config/cpcb_export_metadata.example.json to "
            "config/cpcb_export_metadata.json and complete it from CPCB evidence."
        )
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CPCBMetadataError(f"Could not read valid JSON metadata: {exc}") from exc
    return validate_cpcb_export_metadata(metadata)
