"""Bengaluru air-quality dashboard using CPCB historical Excel workbooks."""
from pathlib import Path

import streamlit as st

from cpcb_excel_data import (
    EXPECTED_STATION_FILES,
    build_station_summary,
    load_cpcb_observations,
)

st.set_page_config(
    page_title="Bengaluru CPCB Air Quality Monitor",
    page_icon="🌫️",
    layout="wide",
)

st.title("🌫️ Bengaluru Air Quality Monitor")
st.caption(
    "Historical observations loaded from the eight CPCB Excel workbooks in "
    "this repository. Missing measurements remain missing; no synthetic or "
    "third-party pollution values are substituted."
)

with st.spinner("Loading CPCB station workbooks..."):
    observations, workbook_audit, workbook_previews = load_cpcb_observations(
        Path(__file__).resolve().parent
    )

parsed_stations = (
    observations["station"].nunique() if not observations.empty else 0
)
total_rows = len(observations)

m1, m2, m3 = st.columns(3)
m1.metric("CPCB station workbooks", f"{len(EXPECTED_STATION_FILES)}")
m2.metric("Stations with parsed observations", f"{parsed_stations}/{len(EXPECTED_STATION_FILES)}")
m3.metric("Parsed pollutant observations", f"{total_rows:,}")

st.subheader("Workbook status")
st.dataframe(workbook_audit, use_container_width=True, hide_index=True)

if observations.empty:
    st.warning(
        "The Excel files may be readable, but no recognised PM2.5/PM10 "
        "measurement table was parsed. Expand the raw workbook previews below "
        "to inspect the column layout; no readings or AQI have been invented."
    )
else:
    st.success(
        f"Loaded {total_rows:,} measured pollutant observations from "
        f"{parsed_stations} CPCB station workbooks."
    )

    st.subheader("Station observations and indicative particulate AQI")
    summary = build_station_summary(observations)
    st.caption(
        "PM-only indicative AQI is calculated from trailing 24-hour pollutant "
        "means, requiring at least 16 hourly values for each pollutant used. "
        "It is not the complete official CPCB AQI."
    )
    st.dataframe(summary, use_container_width=True, hide_index=True)

    station_options = list(EXPECTED_STATION_FILES)
    selected_station = st.selectbox("Inspect station", station_options)
    station_data = observations[observations["station"] == selected_station]
    if not station_data.empty:
        st.subheader(f"{selected_station} — measured history")
        chart_data = station_data.pivot_table(
            index="timestamp", columns="pollutant", values="value", aggfunc="mean"
        ).sort_index()
        st.line_chart(chart_data)
        display = station_data.sort_values("timestamp", ascending=False).copy()
        display["timestamp"] = display["timestamp"].dt.strftime("%d %b %Y %H:%M")
        st.dataframe(display, use_container_width=True, hide_index=True)
        st.download_button(
            "Download parsed CPCB observations (CSV)",
            data=station_data.to_csv(index=False).encode("utf-8"),
            file_name=f"{selected_station.lower().replace(' ', '_')}_cpcb_observations.csv",
            mime="text/csv",
        )

with st.expander("Raw workbook previews (first 12 rows)"):
    for (station, sheet), preview in workbook_previews.items():
        st.markdown(f"**{station} — {sheet}**")
        st.dataframe(preview, use_container_width=True, hide_index=True)

with st.expander("AQI and data-quality notes"):
    st.write(
        "The PM-only indicative index uses the CPCB PM2.5 and PM10 breakpoint "
        "bands. It must not be presented as a complete CPCB AQI because other "
        "pollutants and official data-validity conditions are not included."
    )
    st.write(
        "A 24-hour mean is only calculated when at least 16 hourly values are "
        "available in the trailing 24-hour window. Otherwise the mean and "
        "indicative index remain unavailable."
    )
    st.write(
        "The six stations without workbooks/readings are not assigned values. "
        "The Phase-Shift prediction model is not activated by this dashboard "
        "change and remains separate until validated against measured data."
    )

st.caption("Source files: CPCB historical Excel workbooks committed to this repository.")
