"""Bengaluru air-quality dashboard with an optional interactive road map."""
from pathlib import Path

import folium
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

from bengaluru_roads import identify_road_at_point
from cpcb_live_data import CPCBLiveClient
from supabase_live_store import SupabaseLiveStoreError, store_from_config
from november_model import run_november_model_experiment
from cpcb_workbook_audit import build_cpcb_workbook_audit
from cpcb_excel_data import (
    EXPECTED_STATION_FILES,
    build_station_summary,
    load_cpcb_observations,
)
from data_quality import (build_observation_quality_report, build_recent_window_coverage_report)
from station_metadata import build_station_metadata_audit, validate_station_metadata

st.set_page_config(
    page_title="Bengaluru Road Air Quality Monitor",
    page_icon="🌫️",
    layout="wide",
)

st.title("🌫️ Bengaluru Road Air Quality Monitor")
st.caption(
    "Explore mapped roads across Bengaluru. Select a road on the map to open "
    "its road-specific forecast panel. The road network is from OpenStreetMap; "
    "air-quality measurements remain sourced only from the CPCB workbooks."
)


@st.cache_data(ttl=24 * 60 * 60, show_spinner=False)
def lookup_clicked_road(latitude: float, longitude: float):
    return identify_road_at_point(latitude, longitude)


with st.expander(
    "Interactive Bengaluru road map (optional; no bulk road download)",
    expanded=st.session_state.get("show_road_map", False),
):
    st.caption(
        "The map is rendered from OpenStreetMap tiles, so the app does not "
        "download the entire Bengaluru road network. Click a road to identify "
        "the nearest mapped street. Road identification uses OpenStreetMap "
        "reverse geocoding only after a click."
    )
    if st.button("Open interactive Bengaluru map", key="load_bengaluru_road_map"):
        st.session_state["show_road_map"] = True

    if st.session_state.get("show_road_map", False):
        road_map = folium.Map(
            location=[12.9716, 77.5946],
            zoom_start=12,
            tiles="OpenStreetMap",
            control_scale=True,
            prefer_canvas=True,
        )
        folium.Marker(
            [12.9716, 77.5946],
            tooltip="Bengaluru city centre",
            popup="Bengaluru",
        ).add_to(road_map)
        selected_point = st.session_state.get("selected_map_point")
        if selected_point:
            folium.Marker(
                selected_point,
                tooltip="Selected map location",
                popup="Selected location for road identification",
                icon=folium.Icon(color="red", icon="map-marker"),
            ).add_to(road_map)

        map_result = st_folium(
            road_map,
            height=620,
            use_container_width=True,
            key="bengaluru_interactive_roads",
            returned_objects=["last_clicked", "zoom", "center"],
        )

        clicked = map_result.get("last_clicked") if map_result else None
        if clicked and clicked.get("lat") is not None and clicked.get("lng") is not None:
            click_key = (
                round(float(clicked["lat"]), 6),
                round(float(clicked["lng"]), 6),
            )
            if click_key != st.session_state.get("last_processed_map_click"):
                st.session_state["last_processed_map_click"] = click_key
                st.session_state["selected_map_point"] = [
                    float(clicked["lat"]), float(clicked["lng"])
                ]
                try:
                    with st.spinner("Identifying the selected road in OpenStreetMap..."):
                        st.session_state["selected_road"] = lookup_clicked_road(
                            float(clicked["lat"]), float(clicked["lng"])
                        )
                    st.session_state.pop("road_lookup_error", None)
                except (RuntimeError, ValueError) as exc:
                    st.session_state.pop("selected_road", None)
                    st.session_state["road_lookup_error"] = str(exc)

        selected_road = st.session_state.get("selected_road")
        st.subheader("Selected road")
        if selected_road:
            st.markdown(f"**{selected_road['road_name']}**")
            if selected_road["is_road"]:
                st.write("Map feature: road/street")
            else:
                st.warning(
                    "OpenStreetMap returned a nearby mapped feature, but it did "
                    "not identify a road name. Try clicking closer to the road line."
                )
            st.caption(selected_road["display_name"])
            if selected_road.get("osm_id"):
                st.caption(
                    f"OSM feature: {selected_road.get('osm_type', 'object')} "
                    f"{selected_road['osm_id']}"
                )
            st.info(
                "Road-specific prediction is not available yet. This panel will "
                "display validated PM2.5/PM10 forecasts after the AI layer is "
                "trained and evaluated. No pollution value is inferred from map "
                "tiles or substituted from a nearby station."
            )
        elif st.session_state.get("road_lookup_error"):
            st.warning(st.session_state["road_lookup_error"])
        else:
            st.info("Click a road on the map to identify it and open its forecast panel.")

        st.caption(
            "Map tiles and road lookup © OpenStreetMap contributors, available "
            "under the Open Database License (ODbL). "
            "[Nominatim usage policy](https://operations.osmfoundation.org/policies/nominatim/)."
        )


st.header("CPCB live station feed")
st.caption(
    "Fetch the latest pollutant metrics currently exposed by CPCB's public "
    "dashboard for the eight configured Bengaluru stations. This feed is "
    "separate from the historical Excel workbooks and is not used for AI "
    "training or official AQI recomputation."
)
if st.button("Fetch / refresh CPCB live readings", key="fetch_cpcb_live_readings"):
    try:
        with st.spinner("Requesting live station metrics from CPCB..."):
            st.session_state["cpcb_live_result"] = CPCBLiveClient().fetch_bengaluru()
        st.session_state.pop("cpcb_live_error", None)
        try:
            live_store = store_from_config(st.secrets.get("supabase", {}))
            if live_store is None:
                st.session_state["cpcb_live_archive_result"] = None
                st.session_state["cpcb_live_archive_error"] = (
                    "Manual cloud archiving is not configured. Add the Supabase "
                    "URL and service-role key in Streamlit Community Cloud Secrets."
                )
            else:
                st.session_state["cpcb_live_archive_result"] = (
                    live_store.save_fetch_result(
                        st.session_state["cpcb_live_result"], capture_source="manual"
                    )
                )
                st.session_state.pop("cpcb_live_archive_error", None)
        except Exception as exc:
            st.session_state["cpcb_live_archive_error"] = (
                f"Private cloud archive write failed: {type(exc).__name__}. "
                "The CPCB readings remain available in this app session."
            )
    except Exception as exc:
        st.session_state["cpcb_live_error"] = (
            f"{type(exc).__name__}: {exc}"
        )

if st.session_state.get("cpcb_live_error"):
    st.warning(
        "The CPCB live feed could not be loaded: "
        + st.session_state["cpcb_live_error"]
    )

if st.session_state.get("cpcb_live_archive_error"):
    st.info(st.session_state["cpcb_live_archive_error"])
elif st.session_state.get("cpcb_live_archive_result"):
    archive_result = st.session_state["cpcb_live_archive_result"]
    st.success(
        "Saved to private Supabase cloud archive: "
        f"{archive_result['metric_snapshots']} metric snapshots and "
        f"{archive_result['chart_points']} chart points."
    )

live_result = st.session_state.get("cpcb_live_result")
if live_result:
    st.caption(
        f"CPCB requested hour (India local clock): {live_result['requested_hour_cpcb']} · "
        f"Retrieved: {live_result['retrieved_at_utc']}"
    )
    st.subheader("Station connection status")
    st.dataframe(live_result["stations"], use_container_width=True, hide_index=True)
    if not live_result["metrics"].empty:
        st.subheader("Latest CPCB dashboard pollutant metrics")
        st.dataframe(
            live_result["metrics"],
            use_container_width=True,
            hide_index=True,
        )
        if not live_result["history"].empty:
            live_station = st.selectbox(
                "Live history station",
                sorted(live_result["history"]["Station"].dropna().unique()),
                key="cpcb_live_history_station",
            )
            live_history = live_result["history"][
                live_result["history"]["Station"] == live_station
            ].copy()
            if not live_history.empty:
                live_history["Timestamp"] = pd.to_datetime(
                    live_history["Timestamp"], errors="coerce"
                )
                live_history = live_history.dropna(subset=["Timestamp"])
                if not live_history.empty:
                    live_chart = live_history.pivot_table(
                        index="Timestamp",
                        columns="Pollutant",
                        values="Value",
                        aggfunc="mean",
                    ).sort_index()
                    st.line_chart(live_chart)
    else:
        st.warning(
            "CPCB returned no usable pollutant metrics for the configured "
            "stations. Check station statuses above; no readings are substituted."
        )
else:
    st.info(
        "Live requests are manual to avoid repeatedly querying CPCB. Press the "
        "button to fetch the latest dashboard metrics for the configured stations."
    )
st.caption(
    "Source: CPCB public dashboard endpoint. Values are shown as returned by "
    "CPCB and may be provisional or aggregated. They are not assumed to be raw "
    "15-minute observations and are not yet fed into the AQI or Phase-Shift "
    "training pipeline. Cloud storage preserves the source response; it does "
    "not certify its timestamp or averaging semantics."
)


st.header("CPCB station observations and source-data audit")
with st.spinner("Loading CPCB station workbooks..."):
    observations, workbook_audit, workbook_previews = load_cpcb_observations(
        Path(__file__).resolve().parent
    )
workbook_structure_audit = build_cpcb_workbook_audit(
    Path(__file__).resolve().parent, observations=observations
)

parsed_stations = observations["station"].nunique() if not observations.empty else 0
total_rows = len(observations)

m1, m2, m3 = st.columns(3)
m1.metric("CPCB station workbooks", f"{len(EXPECTED_STATION_FILES)}")
m2.metric(
    "Stations with parsed observations",
    f"{parsed_stations}/{len(EXPECTED_STATION_FILES)}",
)
m3.metric("Parsed pollutant observations", f"{total_rows:,}")

# Make the AI workstream and its remaining evidence gates visible in the app.
metadata_issues = validate_station_metadata()
quality_snapshot = build_observation_quality_report(observations, workbook_audit)
def _contains_positive_count(values) -> bool:
    """Check diagnostic counts without requiring an extra pandas import."""
    for value in values:
        try:
            if float(value) > 0:
                return True
        except (TypeError, ValueError):
            continue
    return False


has_conflicting_duplicates = (
    not workbook_audit.empty
    and "Conflicting duplicate groups" in workbook_audit.columns
    and _contains_positive_count(workbook_audit["Conflicting duplicate groups"])
)
has_bad_timestamps = (
    not quality_snapshot.empty
    and _contains_positive_count(quality_snapshot["Non-hour-aligned timestamps"])
)
has_negative_values = (
    not quality_snapshot.empty
    and _contains_positive_count(quality_snapshot["Negative values"])
)

st.header("AI development status")
st.caption(
    "This section separates completed engineering work from model results. "
    "A status of blocked or pending means the app deliberately withholds "
    "forecasts rather than displaying unvalidated estimates."
)
s1, s2, s3, s4 = st.columns(4)
s1.metric("CPCB stations with data", f"{parsed_stations}/8")
s2.metric("Additional requested stations", "6 unavailable")
s3.metric("Spatial metadata gaps", f"{len(metadata_issues)}")
s4.metric("Forecasts published", "0")

status_rows = [
    {
        "Stage": "CPCB workbook ingestion",
        "Status": "Loaded" if parsed_stations else "No observations parsed",
        "Detail": f"{total_rows:,} parsed pollutant rows across {parsed_stations} workbooks; no synthetic readings.",
    },
    {
        "Stage": "Data-quality audit",
        "Status": (
            "Review required"
            if has_conflicting_duplicates or has_bad_timestamps or has_negative_values
            else "Diagnostics available"
        ),
        "Detail": "Gaps, duplicates, invalid values and coverage are audited; no imputation.",
    },
    {
        "Stage": "CPCB export semantics",
        "Status": "Blocked — confirmation needed",
        "Detail": "Source timezone, hourly aggregation and whether PM values are hourly concentrations or running averages are not verified.",
    },
    {
        "Stage": "Station spatial readiness",
        "Status": "Six-node graph available; 2 stations unresolved" if metadata_issues else "Coordinate records available",
        "Detail": "Six supplied Government OGD coordinate records are configured for graph geometry; cross-check station identity before physical wind-transport use. Peenya and Hombegowda remain unresolved.",
    },
    {
        "Stage": "Station baseline experiments",
        "Status": "Ready after source confirmation" if not has_conflicting_duplicates and not has_bad_timestamps and not has_negative_values else "Blocked — data review",
        "Detail": "Persistence and 24-hour seasonal-naive benchmarks are implemented for 1h, 6h and 24h horizons; metrics have not yet been run.",
    },
    {
        "Stage": "Phase-Shift V1",
        "Status": "Pipeline implemented; awaiting CPCB metadata",
        "Detail": "Six-station graph and offline empirical-lag evaluator are implemented. No CPCB training run or validated forecast has been published.",
    },
    {
        "Stage": "Road-level estimates",
        "Status": "Pending station-model validation",
        "Detail": "Road selection works; road-specific pollution forecasts are not available.",
    },
]
st.dataframe(pd.DataFrame(status_rows), use_container_width=True, hide_index=True)

st.subheader("November 2026 pooled CPCB model experiment")
st.caption(
    "A diagnostic machine-learning run using the November workbooks only. "
    "Each pollutant gets a pooled model trained across the stations that have "
    "enough valid observations. The target is the next available record, not "
    "a claimed 1-hour, 6-hour or 24-hour forecast."
)
@st.cache_resource(show_spinner=False)
def _cached_november_models(data, audit):
    return run_november_model_experiment(data, audit)

with st.spinner("Training and chronologically testing the November CPCB models..."):
    november_report, november_models = _cached_november_models(
        observations, workbook_audit
    )
st.dataframe(november_report, use_container_width=True, hide_index=True)
tested_pollutants = int(
    (november_report["Status"] == "Tested — diagnostic next-record model").sum()
)
st.caption(
    f"{len(november_models)} pooled pollutant model(s) fitted on all eligible "
    f"November records; {tested_pollutants} pollutant(s) completed a held-out "
    "chronological test. Test metrics are compared with a persistence baseline. "
    "The fitted models remain in app-process memory only; no live readings or "
    "trained model files are committed to GitHub."
)
st.info(
    "These results are an initial next-record experiment, not proof of future "
    "forecast accuracy. Fixed-hour forecasts remain disabled until CPCB export "
    "timestamp, cadence, unit and averaging semantics are verified. The manual "
    "CPCB live panel is displayed separately and is not yet accumulated into "
    "training data."
)
st.info(
    "Next gate: confirm the CPCB workbook export timezone, aggregation interval, "
    "and whether PM2.5/PM10 values are hourly concentrations or already-running "
    "averages. The six-node geometry is prepared, but training and forecasts "
    "remain disabled until those semantics are verified. BTM Layout remains included."
)

st.subheader("Workbook status")
st.dataframe(workbook_audit, use_container_width=True, hide_index=True)

with st.expander("CPCB workbook metadata and timestamp evidence"):
    st.dataframe(workbook_structure_audit, use_container_width=True, hide_index=True)
    st.caption(
        "This read-only audit reports workbook properties, sheet structure, PM header labels, "
        "header unit text and the most common spacing between parsed timestamps. "
        "Observed timestamp spacing does not establish the instrument sampling interval. "
        "Excel date cells generally do not encode a timezone, and workbook structure "
        "cannot establish whether pollutant values are raw hourly concentrations or "
        "already-running averages; CPCB export documentation is still required."
    )

with st.expander("Pre-AI data quality and station metadata audit", expanded=True):
    st.markdown(
        "**Observation quality:** hourly gaps, duplicate timestamps, conflicting "
        "duplicates, non-hour-aligned timestamps and extreme values are flagged. "
        "No missing values are filled or corrected."
    )
    quality_report = build_observation_quality_report(observations, workbook_audit)
    st.dataframe(quality_report, use_container_width=True, hide_index=True)
    st.markdown("**Latest available 30-day hourly completeness**")
    recent_coverage = build_recent_window_coverage_report(observations)
    st.dataframe(recent_coverage, use_container_width=True, hide_index=True)
    st.caption(
        "This is a fixed 720-slot window ending at the latest timestamp found in any workbook, "
        "not necessarily the current 30 calendar days. Coverage counts exact hour-aligned "
        "timestamps only; missing hours are not filled. A full-window percentage does not "
        "verify source timezone, units, or whether CPCB values are already running averages."
    )
    st.caption(
        "Hourly coverage is calculated only between each pollutant's first and "
        "last observed timestamps. It does not prove coverage before or after "
        "that range. Timestamps are kept as supplied; confirm the source timezone "
        "before model training."
    )
    st.markdown("**Station identity and spatial readiness**")
    st.dataframe(
        build_station_metadata_audit(),
        use_container_width=True,
        hide_index=True,
    )
    metadata_issues = validate_station_metadata()
    st.warning(
        f"There are {len(metadata_issues)} unresolved station metadata items. "
        "Six supplied coordinate records are configured with their Government "
        "OGD source attribution. Peenya and Hombegowda Nagar remain outside the "
        "spatial graph; station identity should be cross-checked before using "
        "physical wind-transport lags. BTM Layout remains included."
    )

if observations.empty:
    st.warning(
        "The workbooks are readable, but no recognised PM2.5/PM10 "
        "measurement table was parsed. No readings or AQI have been invented."
    )
else:
    st.success(
        f"Loaded {total_rows:,} measured pollutant observations from "
        f"{parsed_stations} CPCB station workbooks."
    )
    st.subheader("Station observations and indicative particulate AQI")
    summary = build_station_summary(observations)
    st.caption(
        "PM-only indicative AQI uses trailing 24-hour pollutant means and "
        "requires at least 16 hourly values. It is not the complete official "
        "CPCB AQI."
    )
    st.dataframe(summary, use_container_width=True, hide_index=True)

    station_options = list(EXPECTED_STATION_FILES)
    selected_station = st.selectbox("Inspect station", station_options)
    station_data = observations[observations["station"] == selected_station]
    if not station_data.empty:
        st.subheader(f"{selected_station} — measured history")
        chart_data = station_data.pivot_table(
            index="timestamp",
            columns="pollutant",
            values="value",
            aggfunc="mean",
        ).sort_index()
        st.line_chart(chart_data)
        display = station_data.sort_values("timestamp", ascending=False).copy()
        display["timestamp"] = display["timestamp"].dt.strftime("%d %b %Y %H:%M")
        st.dataframe(display, use_container_width=True, hide_index=True)
        st.download_button(
            "Download parsed CPCB observations (CSV)",
            data=station_data.to_csv(index=False).encode("utf-8"),
            file_name=(
                f"{selected_station.lower().replace(' ', '_')}_"
                "cpcb_observations.csv"
            ),
            mime="text/csv",
        )

with st.expander("Raw workbook previews (first 12 rows)"):
    for (station, sheet), preview in workbook_previews.items():
        st.markdown(f"**{station} — {sheet}**")
        st.dataframe(preview, use_container_width=True, hide_index=True)

with st.expander("AQI and data-quality notes"):
    st.write(
        "The PM-only indicative index uses CPCB PM2.5 and PM10 breakpoint "
        "bands. It is not a complete official CPCB AQI because other "
        "pollutants and official validity conditions are not included."
    )
    st.write(
        "A trailing 24-hour mean requires at least 16 hourly values. "
        "Otherwise the mean and indicative index remain unavailable."
    )
    st.write(
        "Stations without genuine workbook readings remain unavailable. "
        "The Phase-Shift model is not activated by this map change."
    )

st.caption(
    "Air-quality source: CPCB historical Excel workbooks committed to this "
    "repository. Road geometry: OpenStreetMap contributors."
)
