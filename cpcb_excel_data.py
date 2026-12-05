"""Load timestamped CPCB PM observations without imputing or relabelling them."""
from pathlib import Path
import re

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

POLLUTANT_ALIASES = {
    "PM2.5": {"pm25", "pm2 5", "pm 2 5", "pm2.5", "pm 2.5", "pm2.5 ug m3", "pm 2.5 ug m3", "pm2 5 ug m3", "pm25 ug m3"},
    "PM10": {"pm10", "pm 10", "pm10 ug m3"},
    "NO2": {"no2", "no 2", "nitrogen dioxide", "no2 ug m3", "no 2 ug m3"},
    "SO2": {"so2", "so 2", "sulphur dioxide", "sulfur dioxide", "so2 ug m3", "so 2 ug m3"},
    "CO": {"co", "carbon monoxide", "co mg m3", "co mg m 3"},
    "O3": {"o3", "o 3", "ozone", "o3 ug m3", "o 3 ug m3"},
    "NH3": {"nh3", "nh 3", "ammonia", "nh3 ug m3", "nh 3 ug m3"},
    "Pb": {"pb", "lead", "pb ug m3", "pb mg m3"},
}
DATE_ALIASES = {"date", "datetime", "date time", "timestamp", "to date", "end time"}
TIME_ALIASES = {"time", "hour"}


def _normalise(value):
    value = str(value).strip().lower()
    value = value.replace("µ", "u").replace("μ", "u")
    value = re.sub(r"[^a-z0-9.]+", " ", value)
    return " ".join(value.split())


def _is_date_header(value):
    return value in DATE_ALIASES or value.startswith("date ") or value.startswith("to date")


def _is_pollutant_header(value, pollutant):
    if value in POLLUTANT_ALIASES[pollutant]:
        return True
    # Accept a recognised pollutant label followed by an explicit unit suffix.
    prefixes = {
        "PM2.5": ("pm2.5 ", "pm 2.5 ", "pm25 ", "pm 2 5 "),
        "PM10": ("pm10 ", "pm 10 "),
        "NO2": ("no2 ", "no 2 ", "nitrogen dioxide "),
        "SO2": ("so2 ", "so 2 ", "sulphur dioxide ", "sulfur dioxide "),
        "CO": ("co ", "carbon monoxide "),
        "O3": ("o3 ", "o 3 ", "ozone "),
        "NH3": ("nh3 ", "nh 3 ", "ammonia "),
        "Pb": ("pb ", "lead "),
    }
    return value.startswith(prefixes[pollutant])


def _find_header(raw):
    """Find a row containing a timestamp field and at least one recognised CPCB pollutant column."""
    for row_index in range(min(len(raw), 50)):
        values = [_normalise(v) for v in raw.iloc[row_index].tolist()]
        has_date = any(_is_date_header(v) for v in values)
        has_pm = any(
            _is_pollutant_header(v, pollutant)
            for v in values
            for pollutant in POLLUTANT_ALIASES
        )
        if has_date and has_pm:
            return row_index, values
    return None, None


def _column_for(values, aliases):
    for index, value in enumerate(values):
        if value in aliases or any(
            _is_pollutant_header(value, pollutant)
            for pollutant, known_aliases in POLLUTANT_ALIASES.items()
            if aliases is known_aliases
        ):
            return index
    return None


def _parse_sheet(raw, station):
    header_row, header_values = _find_header(raw)
    if header_row is None:
        return None, "No recognised date/CPCB pollutant header row"

    data = raw.iloc[header_row + 1:].copy()
    data.columns = [
        str(v).strip() if pd.notna(v) else f"unnamed_{i}"
        for i, v in enumerate(raw.iloc[header_row].tolist())
    ]
    # Resolve positions by the normalized header row to tolerate duplicate labels.
    date_pos = next((i for i, value in enumerate(header_values) if _is_date_header(value)), None)
    time_pos = _column_for(header_values, TIME_ALIASES)
    if date_pos is None:
        return None, "No date/time column"

    date_values = data.iloc[:, date_pos].astype(str).str.strip()
    if time_pos is not None and header_values[date_pos] not in {"datetime", "date time", "timestamp"}:
        date_values = date_values + " " + data.iloc[:, time_pos].astype(str).str.strip()
    timestamps = pd.to_datetime(date_values, dayfirst=True, errors="coerce")

    pieces = []
    diagnostics = []
    for pollutant, aliases in POLLUTANT_ALIASES.items():
        pos = next((i for i, value in enumerate(header_values) if _is_pollutant_header(value, pollutant)), None)
        if pos is None:
            continue
        raw_values = data.iloc[:, pos]
        values = pd.to_numeric(raw_values, errors="coerce")
        invalid_timestamps = int((data.iloc[:, date_pos].notna() & timestamps.isna()).sum())
        non_numeric_values = int((raw_values.notna() & values.isna()).sum())
        negative_values = int((values < 0).sum())
        diagnostics.append(
            f"{pollutant}: invalid timestamps={invalid_timestamps}, "
            f"non-numeric={non_numeric_values}, negative={negative_values}"
        )
        part = pd.DataFrame({
            "station": station,
            "timestamp": timestamps,
            "pollutant": pollutant,
            "value": values,
        }).dropna(subset=["timestamp", "value"])
        part = part[part["value"] >= 0]
        if not part.empty:
            pieces.append(part)

    diagnostic_text = "; ".join(diagnostics)
    if not pieces:
        return None, (
            "Header found, but no numeric CPCB pollutant observations parsed"
            + (f"; {diagnostic_text}" if diagnostic_text else "")
        )
    return pd.concat(pieces, ignore_index=True), (
        "Parsed measured CPCB pollutant observations"
        + (f"; {diagnostic_text}" if diagnostic_text else "")
    )


def load_cpcb_observations(root=None):
    """Load recognised timestamped CPCB pollutant observations and return data plus file audit."""
    root = Path(root) if root is not None else Path(__file__).resolve().parent
    observations, audit, previews = [], [], {}

    for station, filename in EXPECTED_STATION_FILES.items():
        path = root / filename
        if not path.is_file():
            audit.append({"Station": station, "Workbook": filename, "Status": "Missing"})
            continue
        try:
            book = pd.ExcelFile(path, engine="openpyxl")
            station_parts = []
            preview_added = False
            messages = []
            for sheet in book.sheet_names:
                raw = pd.read_excel(book, sheet_name=sheet, header=None, dtype=object)
                if not preview_added:
                    previews[(station, sheet)] = raw.head(12)
                    preview_added = True
                parsed, status = _parse_sheet(raw, station)
                if parsed is not None:
                    station_parts.append(parsed)
                    messages.append(f"{sheet}: {len(parsed)} pollutant rows; {status}")
                else:
                    messages.append(f"{sheet}: {status}")
            if station_parts:
                station_data = pd.concat(station_parts, ignore_index=True)
                duplicate_keys = ["station", "timestamp", "pollutant"]
                duplicate_rows = int(
                    station_data.duplicated(duplicate_keys, keep="first").sum()
                )
                conflicting_duplicate_groups = int(
                    (
                        station_data.groupby(duplicate_keys)["value"].nunique()
                        > 1
                    ).sum()
                )
                pollutant_duplicate_metrics = {}
                for pollutant in POLLUTANT_ALIASES:
                    pollutant_data = station_data[
                        station_data["pollutant"] == pollutant
                    ]
                    pollutant_duplicate_metrics[
                        f"{pollutant} duplicate rows removed"
                    ] = int(
                        pollutant_data.duplicated(
                            ["station", "timestamp"], keep="first"
                        ).sum()
                    )
                    pollutant_duplicate_metrics[
                        f"{pollutant} conflicting duplicate groups"
                    ] = int(
                        (
                            pollutant_data.groupby(
                                ["station", "timestamp"]
                            )["value"].nunique() > 1
                        ).sum()
                    )
                observations.append(station_data)
                audit.append({
                    "Station": station,
                    "Workbook": filename,
                    "Status": "Parsed",
                    "Rows": len(station_data),
                    "Duplicate rows removed from dashboard view": duplicate_rows,
                    "Conflicting duplicate groups": conflicting_duplicate_groups,
                    **pollutant_duplicate_metrics,
                    "Latest timestamp (as supplied)": station_data["timestamp"].max().strftime("%d %b %Y %H:%M"),
                    "Details": "; ".join(messages),
                })
            else:
                audit.append({
                    "Station": station,
                    "Workbook": filename,
                    "Status": "Readable; layout not recognised",
                    "Rows": 0,
                    "Latest timestamp (as supplied)": "—",
                    "Details": "; ".join(messages),
                })
        except Exception as exc:
            audit.append({
                "Station": station,
                "Workbook": filename,
                "Status": f"Read error: {type(exc).__name__}",
                "Rows": 0,
                "Latest timestamp (as supplied)": "—",
                "Details": "Workbook could not be parsed",
            })

    combined = (
        pd.concat(observations, ignore_index=True)
        if observations else
        pd.DataFrame(columns=["station", "timestamp", "pollutant", "value"])
    )
    if not combined.empty:
        combined = (
            combined.drop_duplicates(["station", "timestamp", "pollutant"], keep="last")
            .sort_values(["station", "timestamp", "pollutant"])
            .reset_index(drop=True)
        )
    return combined, pd.DataFrame(audit), previews


def _sub_index(value, pollutant):
    if pollutant == "PM2.5":
        bands = [(0, 30, 0, 50), (30, 60, 50, 100), (60, 90, 100, 200),
                 (90, 120, 200, 300), (120, 250, 300, 400), (250, 500, 400, 500)]
    else:
        bands = [(0, 50, 0, 50), (50, 100, 50, 100), (100, 250, 100, 200),
                 (250, 350, 200, 300), (350, 430, 300, 400), (430, 600, 400, 500)]
    for low, high, index_low, index_high in bands:
        if low <= value <= high:
            return index_low + (index_high - index_low) * (value - low) / (high - low)
    return 500.0 if value > bands[-1][1] else 0.0


def build_station_summary(observations):
    """Build station summary and a PM-only indicative 24-hour index.

    Each pollutant's 24-hour mean requires at least 16 hourly observations.
    This is explicitly not the complete CPCB AQI, which needs additional
    pollutant coverage and the official validity rules.
    """
    rows = []
    for station in EXPECTED_STATION_FILES:
        subset = observations[observations["station"] == station]
        row = {"Station": station, "Latest timestamp (as supplied)": "Unavailable",
               "PM2.5 24h mean (µg/m³)": None, "PM10 24h mean (µg/m³)": None,
               "PM-only indicative AQI": None, "AQI category": "Unavailable"}
        if not subset.empty:
            latest = subset["timestamp"].max()
            row["Latest timestamp (as supplied)"] = latest.strftime("%d %b %Y %H:%M")
            window = subset[subset["timestamp"] > latest - pd.Timedelta(hours=24)]
            indices = []
            for pollutant in ("PM2.5", "PM10"):
                values = window.loc[window["pollutant"] == pollutant, "value"].dropna()
                if len(values) >= 16:
                    mean_value = float(values.mean())
                    row[f"{pollutant} 24h mean (µg/m³)"] = round(mean_value, 1)
                    indices.append(_sub_index(mean_value, pollutant))
            if indices:
                aqi = int(round(max(indices)))
                row["PM-only indicative AQI"] = aqi
                row["AQI category"] = (
                    "Good" if aqi <= 50 else "Satisfactory" if aqi <= 100 else
                    "Moderate" if aqi <= 200 else "Poor" if aqi <= 300 else
                    "Very Poor" if aqi <= 400 else "Severe"
                )
        rows.append(row)
    return pd.DataFrame(rows)
