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
from cpcb_excel_data import inspect_cpcb_workbooks

# Keep the dashboard compatible with a deployed copy of kspcb_data.py that
# predates the empty-frame/table helpers.
try:
    from kspcb_data import empty_observations, build_station_table
except ImportError:
    def empty_observations():
        return pd.DataFrame(
            columns=["station", "pollutant", "value", "timestamp", "raw_station"]
        )

    build_station_table = None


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


def get_data_gov_api_key():
    """Read the data.gov.in key from Streamlit secrets or environment."""
    try:
        secret_value = st.secrets.get("DATA_GOV_API_KEY", "")
    except Exception:
        secret_value = ""
    return str(secret_value or os.getenv("DATA_GOV_API_KEY", "")).strip()


def fetch_kspcb_observations(api_key):
    """Fetch official government records; never substitute estimated data."""
    if not api_key:
        return empty_observations(), "DATA_GOV_API_KEY is not configured."

    params = {
        "api-key": api_key,
        "format": "json",
        "limit": 1000,
        "filters[state]": "Karnataka",
        "filters[city]": "Bengaluru",
    }
    try:
        response = requests.get(
            DATA_GOV_URL, params=params, timeout=REQUEST_TIMEOUT
        )
        response.raise_for_status()
        payload = response.json()
        records = payload.get("records", []) if isinstance(payload, dict) else []
        if not isinstance(records, list):
            return empty_observations(), "The government feed returned an invalid records format."
        return parse_government_records(records), "Government feed request completed."
    except requests.Timeout:
        return empty_observations(), "Government feed timed out (Timeout)."
    except requests.ConnectionError:
        return empty_observations(), "Government feed connection failed (ConnectionError)."
    except requests.HTTPError as exc:
        # Show only the status code; never expose request URLs containing the API key.
        status = getattr(getattr(exc, "response", None), "status_code", None)
        detail = (
            f"Government feed returned HTTP {status}."
            if status is not None
            else "Government feed returned an HTTP error (HTTPError)."
        )
        return empty_observations(), detail
    except requests.RequestException as exc:
        # Exception class is safe to display; the exception text may contain the API key.
        return empty_observations(), (
            f"Government feed request failed ({type(exc).__name__})."
        )
    except (ValueError, TypeError) as exc:
        # Do not display raw exception text from a response.
        return empty_observations(), (
            f"Government feed response could not be parsed ({type(exc).__name__})."
        )


def _build_station_table_fallback(observations):
    """Build the fixed 11-station display if older deployed modules lack helpers."""
    expected = {"station", "pollutant", "value", "timestamp"}
    if observations is None or observations.empty or not expected.issubset(observations.columns):
        observations = empty_observations()
    pollutants = ("PM2.5", "PM10", "NO2", "SO2", "CO", "O3", "NH3")
    rows = []
    for station in KSPCB_STATIONS:
        subset = observations[observations["station"] == station]
        row = {"KSPCB CAAQMS station": station}
        latest = subset["timestamp"].max() if not subset.empty else pd.NaT
        row["Latest government observation (IST)"] = (
            latest.strftime("%d %b %Y, %H:%M")
            if pd.notna(latest) else
            ("Timestamp not supplied" if not subset.empty else "Unavailable")
        )
        values = subset.set_index("pollutant")["value"].to_dict() if not subset.empty else {}
        row.update({pollutant: values.get(pollutant) for pollutant in pollutants})
        rows.append(row)
    return pd.DataFrame(rows)






st.title("🚦 Bengaluru Air Quality Monitor")

st.subheader("November 2026 CPCB historical workbook audit")
st.caption(
    "Read-only inspection of the eight CPCB Excel workbooks stored in the "
    "repository root. This step does not yet train the Phase-Shift model or "
    "interpret pollutant columns; the workbook layouts must be verified first."
)
with st.spinner("Inspecting CPCB Excel workbooks..."):
    workbook_inventory, workbook_previews, missing_workbooks = (
        inspect_cpcb_workbooks(Path(__file__).resolve().parent)
    )

if not workbook_inventory.empty:
    st.dataframe(workbook_inventory, use_container_width=True, hide_index=True)
else:
    st.info("No readable CPCB Excel workbooks were found in the repository root.")

if missing_workbooks:
    st.warning("Missing expected workbooks: " + ", ".join(missing_workbooks))

for (station_name, sheet_name), preview in workbook_previews.items():
    with st.expander(f"{station_name} — {sheet_name} (first 12 rows, raw layout)"):
        st.dataframe(preview, use_container_width=True, hide_index=True)

st.divider()

st.markdown(
    "**Data policy:** Government-recorded observations from exactly 11 "
    "KSPCB-operated Bengaluru CAAQMS stations. CPCB-operated stations, "
    "Open-Meteo estimates, and synthetic station readings are excluded."
)

api_key = get_data_gov_api_key()
with st.spinner("Retrieving KSPCB station observations from the government feed..."):
    observations, feed_status = fetch_kspcb_observations(api_key)

station_table = (
    build_station_table(observations)
    if build_station_table is not None
    else _build_station_table_fallback(observations)
)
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
