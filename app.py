"""Bengaluru KSPCB-only CAAQMS dashboard.

This app intentionally shows only government-recorded observations from the
11 KSPCB-operated Bengaluru CAAQMS stations. No gridded estimates, synthetic
station values, or CPCB-operated stations are used as substitutes.
"""
import os
from pathlib import Path

import pandas as pd
import requests
import streamlit as st

from kspcb_data import KSPCB_STATIONS, parse_government_records


st.set_page_config(
    page_title="Bengaluru KSPCB Air Quality Monitor",
    page_icon="🚦",
    layout="wide",
)

DATA_GOV_RESOURCE_ID = "3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69"
DATA_GOV_URL = (
    f"https://api.data.gov.in/resource/{DATA_GOV_RESOURCE_ID}"
)
REQUEST_TIMEOUT = 25


def empty_observations():
    """Return an empty frame with the schema used by the dashboard."""
    return pd.DataFrame(
        columns=["station", "pollutant", "value", "timestamp", "raw_station"]
    )


def get_data_gov_api_key():
    """Read the API key from Streamlit secrets or the environment."""
    try:
        value = st.secrets.get("DATA_GOV_API_KEY", "")
        if value:
            return str(value).strip()
    except Exception:
        pass
    return os.getenv("DATA_GOV_API_KEY", "").strip()


@st.cache_data(ttl=600, show_spinner=False)
def fetch_kspcb_observations(api_key):
    """Fetch government observations, then strictly filter to KSPCB's 11 sites."""
    if not api_key:
        return empty_observations(), "DATA_GOV_API_KEY is not configured."

    params = {
        "api-key": api_key,
        "format": "json",
        "limit": 1000,
        "offset": 0,
        "filters[state]": "Karnataka",
        "filters[city]": "Bengaluru",
    }

    try:
        response = requests.get(
            DATA_GOV_URL,
            params=params,
            timeout=REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        payload = response.json()

        if not isinstance(payload, dict):
            return empty_observations(), "Government API returned an unexpected response."

        records = payload.get("records", [])
        if not records:
            return empty_observations(), "The government API returned no Bengaluru records."

        observations = parse_government_records(records)
        if observations.empty:
            return empty_observations(), (
                "The API responded, but none of its records matched the "
                "11-station KSPCB allowlist."
            )
        return observations, "Government API response received."

    except requests.exceptions.Timeout:
        return empty_observations(), (
            "Connection to the government API timed out. No substitute "
            "pollution data is being displayed."
        )
    except requests.exceptions.ConnectionError:
        return empty_observations(), (
            "Could not connect to api.data.gov.in. This does not establish "
            "that the API key is invalid. No substitute pollution data is "
            "being displayed."
        )
    except requests.exceptions.HTTPError as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        if status is not None:
            return empty_observations(), (
                f"The government API returned HTTP {status}. Check the "
                "resource availability and API-key permissions."
            )
        return empty_observations(), "The government API returned an HTTP error."
    except (ValueError, TypeError, KeyError):
        return empty_observations(), (
            "The government API response could not be parsed. "
            "No substitute pollution data is being displayed."
        )
    except requests.exceptions.RequestException as exc:
        return empty_observations(), (
            f"Government API request failed ({type(exc).__name__}). "
            "Sensitive request details are hidden."
        )


def build_station_table(observations):
    """Return all 11 KSPCB stations, safely handling empty/unavailable feeds."""
    expected_columns = {"station", "pollutant", "value", "timestamp"}
    if observations is None or observations.empty:
        observations = empty_observations()
    elif not expected_columns.issubset(observations.columns):
        # Treat malformed/unknown schemas as unavailable rather than crashing
        # or accidentally displaying values from an unverified source.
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


st.title("🚦 Bengaluru KSPCB CAAQMS Air Quality Monitor")
st.markdown(
    "**Data policy:** Government-recorded observations from exactly 11 "
    "KSPCB-operated Bengaluru CAAQMS stations. CPCB-operated stations, "
    "Open-Meteo estimates, and synthetic station readings are excluded."
)

api_key = get_data_gov_api_key()
with st.spinner("Retrieving KSPCB station observations from the government feed..."):
    observations, feed_status = fetch_kspcb_observations(api_key)

station_table = build_station_table(observations)
stations_with_data = (
    observations["station"].nunique() if not observations.empty else 0
)

k1, k2, k3 = st.columns(3)
k1.metric("KSPCB CAAQMS stations in scope", len(KSPCB_STATIONS))
k2.metric("Stations with returned observations", f"{stations_with_data} / 11")
if not observations.empty and observations["timestamp"].notna().any():
    newest = observations["timestamp"].max()
    newest_label = newest.strftime("%d %b %Y, %H:%M")
else:
    newest_label = "Unavailable"
k3.metric("Newest source timestamp", newest_label)

if observations.empty:
    st.warning(
        f"Government station observations are currently unavailable. "
        f"{feed_status} The dashboard will not replace missing readings "
        "with estimates or values from another monitoring network."
    )
else:
    st.success(
        f"Retrieved government observations for {stations_with_data} "
        "of the 11 KSPCB stations."
    )

st.subheader("11 KSPCB continuous monitoring stations")
st.caption(
    "Blank cells mean that the government feed did not return that pollutant "
    "for the station. Values are shown as supplied by the source."
)
st.dataframe(
    station_table,
    use_container_width=True,
    hide_index=True,
)

if not observations.empty:
    st.subheader("Returned government observations")
    display = observations.copy()
    display["timestamp"] = display["timestamp"].dt.strftime(
        "%d %b %Y, %H:%M"
    )
    display = display.rename(
        columns={
            "station": "KSPCB station",
            "pollutant": "Pollutant",
            "value": "Government-reported value",
            "timestamp": "Source timestamp",
            "raw_station": "Government station name",
        }
    )
    st.dataframe(display, use_container_width=True, hide_index=True)
    st.download_button(
        "Download returned government observations (CSV)",
        data=observations.to_csv(index=False).encode("utf-8"),
        file_name="bengaluru_11_kspcb_caaqms_observations.csv",
        mime="text/csv",
    )

with st.expander("Station scope and source details"):
    st.markdown("**KSPCB stations included**")
    for station in KSPCB_STATIONS:
        st.write(f"- {station}")
    st.markdown("**Government data source**")
    st.write(
        "data.gov.in resource: Real Time Air Quality Index from various "
        "locations (CPCB CAAQMS feed). The app applies a strict station "
        "allowlist so only the 11 named KSPCB stations are displayed."
    )
    st.write(f"Feed status: {feed_status}")
    st.markdown("**Important limitations**")
    st.write(
        "The dashboard displays source-reported pollutant observations. "
        "It does not manufacture missing values, infer station readings "
        "from nearby locations, or calculate a complete CPCB AQI from an "
        "incomplete pollutant set."
    )
    st.write(
        "Historical KSPCB station reports are available from the "
        "KSPCB environmental monitoring page."
    )
    st.link_button(
        "KSPCB official air monitoring page",
        "https://kspcb.karnataka.gov.in/environmental-monitoring/air",
    )

st.caption(
    "Government-data-only prototype. If the official feed is unavailable, "
    "station values remain unavailable rather than being estimated."
)
