"""Quality diagnostics for CPCB observations; never repair or impute readings."""
from __future__ import annotations

import pandas as pd

from cpcb_excel_data import EXPECTED_STATION_FILES

REQUIRED_COLUMNS = {"station", "timestamp", "pollutant", "value"}
POLLUTANTS = ("PM2.5", "PM10")


def _audit_count(value) -> int:
    """Convert an optional workbook-audit count to an integer safely."""
    if pd.isna(value):
        return 0
    return int(value)


def build_observation_quality_report(
    observations: pd.DataFrame,
    workbook_audit: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Return one diagnostic row per expected station and PM pollutant.

    Coverage is measured only between the first and last valid observation.
    The >1000 outlier flag is a review heuristic in source units; it does not
    assume or assert a measurement unit.
    It does not imply that leading/trailing hours or the workbook's full
    requested reporting period are present. Timestamps are not timezone-
    converted; source timezone must be confirmed before model training.
    """
    missing_columns = REQUIRED_COLUMNS.difference(observations.columns)
    if missing_columns:
        raise ValueError(
            "Observation data is missing required columns: "
            + ", ".join(sorted(missing_columns))
        )

    audit_by_station = {}
    if workbook_audit is not None and not workbook_audit.empty:
        if "Station" in workbook_audit.columns:
            audit_by_station = workbook_audit.set_index("Station").to_dict("index")

    rows = []
    for station in EXPECTED_STATION_FILES:
        for pollutant in POLLUTANTS:
            subset = observations.loc[
                (observations["station"] == station)
                & (observations["pollutant"] == pollutant),
                ["timestamp", "value"],
            ].copy()
            subset["timestamp"] = pd.to_datetime(
                subset["timestamp"], errors="coerce"
            )
            subset["value"] = pd.to_numeric(subset["value"], errors="coerce")
            invalid_rows = int(
                subset["timestamp"].isna().sum() + subset["value"].isna().sum()
            )
            subset = subset.dropna(subset=["timestamp", "value"])
            negative_count = int((subset["value"] < 0).sum())
            extreme_count = int((subset["value"] > 1000).sum())
            duplicate_count = int(
                subset.duplicated(["timestamp"], keep="first").sum()
            )
            duplicate_groups = subset.groupby("timestamp")["value"].nunique()
            conflicting_count = int((duplicate_groups > 1).sum())
            workbook_row = audit_by_station.get(station, {})
            duplicate_count = max(
                duplicate_count,
                _audit_count(workbook_row.get(f"{pollutant} duplicate rows removed", 0)),
            )
            conflicting_count = max(
                conflicting_count,
                _audit_count(
                    workbook_row.get(
                        f"{pollutant} conflicting duplicate groups", 0
                    )
                ),
            )
            non_hourly_count = int(
                (
                    (subset["timestamp"].dt.minute != 0)
                    | (subset["timestamp"].dt.second != 0)
                    | (subset["timestamp"].dt.microsecond != 0)
                ).sum()
            )

            if subset.empty:
                rows.append({
                    "Station": station,
                    "Pollutant": pollutant,
                    "Observations": 0,
                    "First timestamp": "—",
                    "Last timestamp": "—",
                    "Expected hourly slots (within range)": 0,
                    "Missing hourly slots (within range)": 0,
                    "Hourly coverage (%)": None,
                    "Duplicate timestamps": 0,
                    "Conflicting duplicate timestamps": 0,
                    "Non-hour-aligned timestamps": 0,
                    "Negative values": 0,
                    "Values > 1000 (source units; review)": 0,
                    "Invalid rows in supplied frame": 0,
                    "Status": "No observations",
                })
                continue

            subset = subset.sort_values("timestamp")
            unique_hours = subset["timestamp"].dt.floor("h").nunique()
            first = subset["timestamp"].min()
            last = subset["timestamp"].max()
            expected_hours = len(
                pd.date_range(first.floor("h"), last.floor("h"), freq="h")
            )
            missing_hours = max(expected_hours - unique_hours, 0)
            coverage = 100.0 * unique_hours / expected_hours if expected_hours else 0.0

            review_reasons = []
            if duplicate_count:
                review_reasons.append("duplicates")
            if conflicting_count:
                review_reasons.append("conflicting duplicates")
            if non_hourly_count:
                review_reasons.append("non-hourly timestamps")
            if negative_count:
                review_reasons.append("negative values")
            if extreme_count:
                review_reasons.append("extreme values")
            if invalid_rows:
                review_reasons.append("invalid rows")

            if review_reasons:
                status = "Review: " + ", ".join(review_reasons)
            elif missing_hours:
                status = "Hourly gaps detected"
            else:
                status = "Continuous hourly within observed range"

            rows.append({
                "Station": station,
                "Pollutant": pollutant,
                "Observations": len(subset),
                "First timestamp": first.strftime("%Y-%m-%d %H:%M"),
                "Last timestamp": last.strftime("%Y-%m-%d %H:%M"),
                "Expected hourly slots (within range)": expected_hours,
                "Missing hourly slots (within range)": missing_hours,
                "Hourly coverage (%)": round(coverage, 1),
                "Duplicate timestamps": duplicate_count,
                "Conflicting duplicate timestamps": conflicting_count,
                "Non-hour-aligned timestamps": non_hourly_count,
                "Negative values": negative_count,
                "Values > 1000 (source units; review)": extreme_count,
                "Invalid rows in supplied frame": invalid_rows,
                "Status": status,
            })

    return pd.DataFrame(rows)
