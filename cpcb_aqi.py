"""CPCB National AQI sub-index and composite calculation primitives.

Inputs must already be correctly averaged CPCB concentration windows. This
module deliberately does not resample, roll, timezone-convert, or impute raw
workbook observations; those transformations require verified export semantics.
"""
from __future__ import annotations

from math import floor, isfinite
from typing import Mapping

# (concentration lower, concentration upper, AQI lower, AQI upper).
# Concentration bounds follow CPCB's published health-breakpoint table.
# The final band is open-ended and capped at AQI 500.
CPCB_BREAKPOINTS = {
    "PM2.5": (
        (0, 30, 0, 50), (31, 60, 51, 100), (61, 90, 101, 200),
        (91, 120, 201, 300), (121, 250, 301, 400), (251, None, 401, 500),
    ),
    "PM10": (
        (0, 50, 0, 50), (51, 100, 51, 100), (101, 250, 101, 200),
        (251, 350, 201, 300), (351, 430, 301, 400), (431, None, 401, 500),
    ),
    "NO2": (
        (0, 40, 0, 50), (41, 80, 51, 100), (81, 180, 101, 200),
        (181, 280, 201, 300), (281, 400, 301, 400), (401, None, 401, 500),
    ),
    "SO2": (
        (0, 40, 0, 50), (41, 80, 51, 100), (81, 380, 101, 200),
        (381, 800, 201, 300), (801, 1600, 301, 400), (1601, None, 401, 500),
    ),
    "CO": (
        (0.0, 1.0, 0, 50), (1.1, 2.0, 51, 100), (2.1, 10.0, 101, 200),
        (10.1, 17.0, 201, 300), (17.1, 34.0, 301, 400),
        (34.1, None, 401, 500),
    ),
    "O3": (
        (0, 50, 0, 50), (51, 100, 51, 100), (101, 168, 101, 200),
        (169, 208, 201, 300), (209, 748, 301, 400), (749, None, 401, 500),
    ),
    "NH3": (
        (0, 200, 0, 50), (201, 400, 51, 100), (401, 800, 101, 200),
        (801, 1200, 201, 300), (1201, 1800, 301, 400),
        (1801, None, 401, 500),
    ),
    "Pb": (
        (0.0, 0.5, 0, 50), (0.6, 1.0, 51, 100), (1.1, 2.0, 101, 200),
        (2.1, 3.0, 201, 300), (3.1, 3.5, 301, 400),
        (3.6, None, 401, 500),
    ),
}

AVERAGING_WINDOWS = {
    "PM2.5": "24-hour",
    "PM10": "24-hour",
    "NO2": "24-hour",
    "SO2": "24-hour",
    "NH3": "24-hour",
    "Pb": "24-hour",
    "CO": "8-hour",
    "O3": "8-hour",
}
PM_POLLUTANTS = frozenset(("PM2.5", "PM10"))
MIN_VALID_HOURS = 16
AQI_CATEGORIES = (
    (0, 50, "Good"),
    (51, 100, "Satisfactory"),
    (101, 200, "Moderate"),
    (201, 300, "Poor"),
    (301, 400, "Very Poor"),
    (401, 500, "Severe"),
)


def _validated_concentration(value: object, pollutant: str) -> float:
    try:
        concentration = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{pollutant} concentration must be numeric.") from exc
    if not isfinite(concentration) or concentration < 0:
        raise ValueError(f"{pollutant} concentration must be finite and non-negative.")
    # CPCB breakpoint bands are published in whole units, except CO and Pb,
    # whose bands are expressed to one decimal place. Truncate to that precision
    # before locating the published band.
    precision = 10 if pollutant in {"CO", "Pb"} else 1
    return floor(concentration * precision + 1e-10) / precision


def calculate_sub_index(
    pollutant: str,
    concentration: float,
) -> int:
    """Convert an already-averaged concentration to its CPCB sub-index.

    Concentration units: mg/m3 for CO; µg/m3 for the other pollutants.
    Values above the final severe breakpoint are capped at AQI 500.
    """
    if pollutant not in CPCB_BREAKPOINTS:
        raise ValueError(f"Unsupported CPCB AQI pollutant: {pollutant}")
    value = _validated_concentration(concentration, pollutant)

    for low, high, index_low, index_high in CPCB_BREAKPOINTS[pollutant]:
        if value >= low and (high is None or value <= high):
            if high is None:
                return 500
            if high == low:
                return int(index_high)
            index = index_low + (
                (value - low) * (index_high - index_low) / (high - low)
            )
            return min(500, max(0, int(round(index))))
    # Published tables use discrete concentration bands. A gap after
    # truncation indicates a malformed or unsupported breakpoint definition.
    raise ValueError(f"No CPCB breakpoint band for {pollutant} concentration {value}.")


def calculate_cpcb_aqi(
    pollutant_windows: Mapping[str, Mapping[str, object]],
) -> dict:
    """Calculate pollutant sub-indices and a CPCB composite AQI when eligible.

    Each pollutant entry must contain:
      - concentration: its already-computed 24-hour mean (or 8-hour mean for
        CO/O3), in the CPCB breakpoint-table units;
      - valid_hours: number of valid hourly source observations in the
        preceding 24-hour period (minimum 16 for a sub-index).

    For O3 only, an optional ozone_1h_concentration may be supplied. If the
    8-hour O3 mean exceeds 208 µg/m3, the CPCB severe-range exception uses this
    1-hour value for the mathematical sub-index. If it is absent, the O3
    sub-index is withheld rather than guessed.

    This function does not calculate those rolling means from workbook rows.
    """
    if not isinstance(pollutant_windows, Mapping):
        raise TypeError("pollutant_windows must be a pollutant-to-window mapping.")

    sub_indices = {}
    for pollutant, window in pollutant_windows.items():
        if pollutant not in CPCB_BREAKPOINTS:
            raise ValueError(f"Unsupported CPCB AQI pollutant: {pollutant}")
        if not isinstance(window, Mapping):
            raise TypeError(f"{pollutant} window must be a mapping.")

        try:
            valid_hours = int(window.get("valid_hours", 0))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{pollutant} valid_hours must be an integer.") from exc
        if valid_hours < 0 or valid_hours > 24:
            raise ValueError(f"{pollutant} valid_hours must be between 0 and 24.")

        result = {
            "averaging_window": AVERAGING_WINDOWS[pollutant],
            "valid_hours": valid_hours,
            "sub_index": None,
            "status": "insufficient_data",
            "concentration_used": None,
        }
        if valid_hours < MIN_VALID_HOURS:
            sub_indices[pollutant] = result
            continue

        concentration = window.get("concentration")
        if concentration is None:
            result["status"] = "missing_concentration"
            sub_indices[pollutant] = result
            continue

        concentration_used = concentration
        if pollutant == "O3":
            eight_hour_value = _validated_concentration(concentration, pollutant)
            if eight_hour_value > 208:
                one_hour_value = window.get("ozone_1h_concentration")
                if one_hour_value is None:
                    result["status"] = "missing_ozone_1h_exception_value"
                    sub_indices[pollutant] = result
                    continue
                concentration_used = one_hour_value

        result["concentration_used"] = float(concentration_used)
        result["sub_index"] = calculate_sub_index(pollutant, concentration_used)
        result["status"] = "valid"
        sub_indices[pollutant] = result

    valid = {
        pollutant: item["sub_index"]
        for pollutant, item in sub_indices.items()
        if item["sub_index"] is not None
    }
    has_pm = any(pollutant in valid for pollutant in PM_POLLUTANTS)
    eligible = len(valid) >= 3 and has_pm

    if not eligible:
        return {
            "status": "insufficient_pollutant_coverage",
            "aqi": None,
            "category": None,
            "dominant_pollutant": None,
            "valid_pollutant_count": len(valid),
            "sub_indices": sub_indices,
        }

    dominant_pollutant = max(valid, key=valid.get)
    aqi = valid[dominant_pollutant]
    category = next(
        label for low, high, label in AQI_CATEGORIES if low <= aqi <= high
    )
    return {
        "status": "valid",
        "aqi": aqi,
        "category": category,
        "dominant_pollutant": dominant_pollutant,
        "valid_pollutant_count": len(valid),
        "sub_indices": sub_indices,
    }
