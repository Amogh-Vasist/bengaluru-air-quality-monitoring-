"""Build conservative hourly windows for the CPCB AQI calculation core.

This module only accepts explicitly reviewed source semantics. It deliberately
rejects pre-averaged CPCB running-average values to prevent double averaging.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pandas as pd

from cpcb_aqi import AVERAGING_WINDOWS, CPCB_BREAKPOINTS

EXPECTED_UNITS = {
    "CO": "mg/m3",
    **{name: "ug/m3" for name in CPCB_BREAKPOINTS if name != "CO"},
}


class CPCBWindowError(ValueError):
    """Raised when source semantics or observations are unsafe to process."""


@dataclass(frozen=True)
class CPCBSourceSemantics:
    """Machine-readable, evidence-backed interpretation of workbook values."""

    review_status: str
    timezone: str
    timestamp_label_convention: str
    record_cadence_minutes: int
    value_semantics: str
    partial_hour_handling: str
    units: dict[str, str]
    evidence_reference: str
    evidence_summary: str

    def validate(self) -> None:
        if self.review_status != "verified":
            raise CPCBWindowError("CPCB source semantics are not reviewed and verified.")
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, TypeError) as exc:
            raise CPCBWindowError("A valid IANA source timezone is required.") from exc
        if self.timestamp_label_convention not in {"interval_start", "interval_end"}:
            raise CPCBWindowError("Timestamp labels must be interval_start or interval_end.")
        if self.record_cadence_minutes != 60:
            raise CPCBWindowError("Only verified 60-minute source records are supported.")
        if self.value_semantics != "hourly_mean_concentration":
            raise CPCBWindowError(
                "Only raw hourly mean concentrations are accepted; pre-averaged "
                "or running-average values must not be averaged again."
            )
        if self.partial_hour_handling != "excluded":
            raise CPCBWindowError("Partial-hour records must be excluded by the source export.")
        if not isinstance(self.units, dict):
            raise CPCBWindowError("A pollutant unit map is required.")
        for pollutant, expected in EXPECTED_UNITS.items():
            if self.units.get(pollutant) != expected:
                raise CPCBWindowError(
                    f"{pollutant} must be explicitly confirmed in {expected}."
                )
        if not isinstance(self.evidence_reference, str) or not self.evidence_reference.strip():
            raise CPCBWindowError("A CPCB evidence reference is required.")
        if not isinstance(self.evidence_summary, str) or not self.evidence_summary.strip():
            raise CPCBWindowError("A summary of the CPCB evidence is required.")


def _aware_issue_time(issue_time, timezone: str) -> pd.Timestamp:
    issue = pd.Timestamp(issue_time)
    if issue.tzinfo is None:
        raise CPCBWindowError("issue_time must include an explicit timezone offset.")
    return issue.tz_convert(timezone)


def build_cpcb_pollutant_windows(
    observations: pd.DataFrame,
    *,
    station: str,
    issue_time,
    semantics: CPCBSourceSemantics,
) -> dict[str, dict]:
    """Create CPCB AQI inputs for one station and one assessment time.

    Input columns: station, timestamp, pollutant, value. Source timestamps are
    expected to be timezone-naive labels in the verified source timezone.
    interval_start labels are shifted forward by one hour to their availability
    time; interval_end labels are already availability times.
    """
    semantics.validate()
    if not isinstance(observations, pd.DataFrame):
        raise CPCBWindowError("observations must be a pandas DataFrame.")
    required = {"station", "timestamp", "pollutant", "value"}
    if not required.issubset(observations.columns):
        raise CPCBWindowError(f"observations must contain columns: {sorted(required)}")
    if not isinstance(station, str) or not station.strip():
        raise CPCBWindowError("A station name is required.")

    issue = _aware_issue_time(issue_time, semantics.timezone)
    if issue.minute or issue.second or issue.microsecond:
        raise CPCBWindowError("issue_time must align to a complete hourly boundary.")
    data = observations.loc[
        observations["station"] == station,
        ["timestamp", "pollutant", "value"],
    ].copy()
    if data.empty:
        return {
            pollutant: {"concentration": None, "valid_hours": 0}
            for pollutant in CPCB_BREAKPOINTS
        }

    parsed = pd.to_datetime(data["timestamp"], errors="coerce")
    if parsed.isna().any():
        raise CPCBWindowError("Unparseable timestamps are present for the selected station.")
    if getattr(parsed.dt, "tz", None) is not None:
        raise CPCBWindowError(
            "Workbook timestamps must be timezone-naive; source timezone is applied here."
        )
    try:
        local = parsed.dt.tz_localize(
            semantics.timezone, ambiguous="raise", nonexistent="raise"
        )
    except (TypeError, ValueError) as exc:
        raise CPCBWindowError("Timestamps cannot be safely localized to the source timezone.") from exc

    if ((local.dt.minute != 0) | (local.dt.second != 0) | (local.dt.microsecond != 0)).any():
        raise CPCBWindowError("Non-hour-aligned source timestamps are not supported.")
    availability = (
        local + pd.Timedelta(hours=1)
        if semantics.timestamp_label_convention == "interval_start"
        else local
    )
    data["available_at"] = availability
    data["value_numeric"] = pd.to_numeric(data["value"], errors="coerce")
    malformed_values = data["value"].notna() & data["value_numeric"].isna()
    if malformed_values.any():
        raise CPCBWindowError("Non-numeric pollutant values must be resolved, not silently dropped.")
    data["pollutant"] = data["pollutant"].astype(str)

    unknown = sorted(set(data["pollutant"].dropna()) - set(CPCB_BREAKPOINTS))
    if unknown:
        raise CPCBWindowError(f"Unsupported pollutant names: {unknown}")
    selected = data[data["pollutant"].isin(CPCB_BREAKPOINTS)].copy()
    if selected.duplicated(["pollutant", "available_at"]).any():
        raise CPCBWindowError("Duplicate station/pollutant hourly records must be resolved first.")

    numeric = selected["value_numeric"].dropna()
    if ((numeric < 0) | (~numeric.map(lambda value: isfinite(float(value))))).any():
        raise CPCBWindowError("Negative or non-finite pollutant values are not allowed.")

    result = {}
    for pollutant in CPCB_BREAKPOINTS:
        pollutant_data = selected[selected["pollutant"] == pollutant].dropna(
            subset=["value_numeric"]
        )
        pollutant_data = pollutant_data[
            pollutant_data["available_at"] <= issue
        ].sort_values("available_at")
        last_24h = pollutant_data[
            pollutant_data["available_at"] > issue - pd.Timedelta(hours=24)
        ]
        valid_hours = int(last_24h["available_at"].nunique())
        entry = {"concentration": None, "valid_hours": valid_hours}

        if valid_hours >= 16:
            if AVERAGING_WINDOWS[pollutant] == "24-hour":
                entry["concentration"] = float(last_24h["value_numeric"].mean())
            else:
                last_8h = pollutant_data[
                    pollutant_data["available_at"] > issue - pd.Timedelta(hours=8)
                ]
                if last_8h["available_at"].nunique() == 8:
                    expected = pd.date_range(end=issue, periods=8, freq="h")
                    if set(last_8h["available_at"]) == set(expected):
                        entry["concentration"] = float(last_8h["value_numeric"].mean())

        if pollutant == "O3" and entry["concentration"] is not None:
            latest_hour = pollutant_data[
                pollutant_data["available_at"] == issue
            ]
            if len(latest_hour) == 1:
                entry["ozone_1h_concentration"] = float(
                    latest_hour.iloc[0]["value_numeric"]
                )

        result[pollutant] = entry

    return result
