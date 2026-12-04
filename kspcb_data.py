"""Strict allowlist and parsing for Bengaluru KSPCB CAAQMS observations.

Only records belonging to the 11 KSPCB-operated Bengaluru CAAQMS stations
are accepted. CPCB-operated stations and non-government estimates are excluded.
"""
import re

import pandas as pd


# Names are based on KSPCB Bengaluru CAAQMS station listings and reports.
# Aliases accommodate common official naming variations in CPCB data exports.
KSPCB_STATIONS = {
    "City Railway Station (Majestic)": (
        "city railway station",
        "city railway station majestic",
    ),
    "Nisarga Bhavan (Saneguruvanahalli)": (
        "nisarga bhavan",
        "saneguruvanahalli",
        "sanegurava halli",
    ),
    "Veterinary College (Hebbal)": (
        "veterinary college",
        "hebbal",
    ),
    "Shalini Ground (Jayanagar 5th Block)": (
        "shalini ground",
        "jayanagar 5th block",
        "jayanagar",
    ),
    "KAVIKA (Mysore Road)": (
        "kavika",
        "mysore road",
    ),
    "NIMHANS (Hombegowda Nagar)": (
        "nimhans",
        "hombegowda nagar",
    ),
    "HSR Layout (Central Silk Board)": (
        "hsr layout",
        "central silk board",
        "silk board",
    ),
    "Jigani Industrial Area (Anekal)": (
        "jigani industrial area",
        "jigani",
    ),
    "RV College of Engineering (Kengeri)": (
        "rv college of engineering",
        "r v college of engineering",
        "rvce",
        "mailasandra",
    ),
    "Kasturinagar (RTO)": (
        "kasturinagar",
        "kasturi nagar",
    ),
    "NTTF (Peenya Industrial Area)": (
        "nttf",
        "peenya industrial area",
    ),
}


def normalise_name(value):
    """Lowercase a name and remove punctuation and repeated whitespace."""
    value = str(value or "").lower()
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return " ".join(value.split())


def identify_kspcb_station(raw_name):
    """Return an allowlisted KSPCB station or None.

    Matching is deliberately conservative. It requires an explicit alias
    to occur as a complete phrase in the government station name.
    """
    name = normalise_name(raw_name)
    if not name:
        return None

    for canonical, aliases in KSPCB_STATIONS.items():
        for alias in aliases:
            normalised_alias = normalise_name(alias)
            if (
                name == normalised_alias
                or f" {normalised_alias} " in f" {name} "
            ):
                return canonical
    return None


def parse_government_records(records):
    """Parse data.gov.in-style records and retain only KSPCB station rows.

    Supports both 'avg_value' (current resource schema) and the older
    'pollutant_avg' field. Returns a tidy DataFrame with measured values
    and source timestamps; it never synthesizes missing observations.
    """
    if not records:
        return pd.DataFrame(
            columns=["station", "pollutant", "value", "timestamp", "raw_station"]
        )

    frame = pd.DataFrame(records)
    required = {"station", "pollutant_id"}
    if not required.issubset(frame.columns):
        raise ValueError(
            "Government response is missing station or pollutant_id fields."
        )

    value_column = (
        "avg_value" if "avg_value" in frame.columns
        else "pollutant_avg" if "pollutant_avg" in frame.columns
        else None
    )
    if value_column is None:
        raise ValueError(
            "Government response contains neither avg_value nor pollutant_avg."
        )

    frame["raw_station"] = frame["station"].astype(str).str.strip()
    frame["station"] = frame["raw_station"].map(identify_kspcb_station)
    frame = frame[frame["station"].notna()].copy()

    frame["value"] = pd.to_numeric(frame[value_column], errors="coerce")
    frame["pollutant"] = (
        frame["pollutant_id"].astype(str).str.upper().str.strip()
    )
    frame["timestamp"] = pd.to_datetime(
        frame.get("last_update", pd.Series(index=frame.index, dtype="object")),
        dayfirst=True,
        errors="coerce",
    )
    frame = frame.dropna(subset=["value", "pollutant"])
    frame = frame[
        ["station", "pollutant", "value", "timestamp", "raw_station"]
    ]

    if frame.empty:
        return frame

    # Keep the newest government observation for each station/pollutant.
    frame = frame.sort_values("timestamp", na_position="first")
    return frame.drop_duplicates(
        subset=["station", "pollutant"],
        keep="last",
    ).reset_index(drop=True)


def empty_observations():
    """Return an empty frame with the canonical government observation schema."""
    return pd.DataFrame(
        columns=["station", "pollutant", "value", "timestamp", "raw_station"]
    )


def build_station_table(observations):
    """Return all 11 KSPCB stations, safely marking missing readings unavailable."""
    expected_columns = {"station", "pollutant", "value", "timestamp"}
    if observations is None or observations.empty:
        observations = empty_observations()
    elif not expected_columns.issubset(observations.columns):
        observations = empty_observations()

    rows = []
    pollutants = ("PM2.5", "PM10", "NO2", "SO2", "CO", "O3", "NH3")
    for station in KSPCB_STATIONS:
        subset = observations[observations["station"] == station]
        row = {"KSPCB CAAQMS station": station}
        if subset.empty:
            row["Latest government observation (IST)"] = "Unavailable"
            for pollutant in pollutants:
                row[pollutant] = None
        else:
            latest_timestamp = subset["timestamp"].max()
            row["Latest government observation (IST)"] = (
                latest_timestamp.strftime("%d %b %Y, %H:%M")
                if pd.notna(latest_timestamp)
                else "Timestamp not supplied"
            )
            latest_by_pollutant = subset.set_index("pollutant")["value"].to_dict()
            for pollutant in pollutants:
                row[pollutant] = latest_by_pollutant.get(pollutant)
        rows.append(row)
    return pd.DataFrame(rows)
