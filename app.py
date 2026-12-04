"""Bengaluru air-quality dashboard with an optional interactive road map."""
from pathlib import Path

import folium
import streamlit as st
from streamlit_folium import st_folium

from bengaluru_roads import fetch_bengaluru_roads, nearest_road_to_point
from cpcb_excel_data import (
    EXPECTED_STATION_FILES,
    build_station_summary,
    load_cpcb_observations,
)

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
def load_road_features(include_local_roads: bool = False):
    return fetch_bengaluru_roads(include_local_roads=include_local_roads)


with st.expander("Interactive Bengaluru road map (optional; loads on demand)", expanded=False):
    st.caption(
        "The map is optional and loads only when requested. Major roads are "
        "loaded first to keep the dashboard responsive. Local streets can be "
        "included separately, but may take longer."
    )
    include_local_roads = st.checkbox(
        "Include residential, service and other local roads (slower)",
        value=False,
        key="include_local_roads",
    )
    if st.button("Load / refresh interactive road map", key="load_bengaluru_road_map"):
        st.session_state["show_road_map"] = True
    if st.session_state.get("show_road_map", False):
        try:
            with st.spinner("Loading major Bengaluru roads from OpenStreetMap..."):
                road_data = load_road_features(include_local_roads)
            road_count = len(road_data["features"])
        except Exception as exc:
            road_data = None
            road_count = 0
            road_error = str(exc)

        if road_data:
            st.subheader("Explore road-specific air-quality forecasts")
            st.caption(
                f"Displaying {road_count:,} mapped road features. "
                + (
                    "Local roads are included."
                    if include_local_roads
                    else "Showing major roads first; local roads are excluded for speed."
                )
            )

            road_map = folium.Map(
                location=[12.9716, 77.5946],
                zoom_start=11,
                tiles="OpenStreetMap",
                control_scale=True,
                prefer_canvas=True,
            )

            road_colours = {
                "Motorway": "#7c3aed",
                "Trunk": "#dc2626",
                "Primary": "#ea580c",
                "Secondary": "#d97706",
                "Tertiary": "#ca8a04",
                "Residential": "#2563eb",
                "Unclassified": "#64748b",
                "Service": "#0f766e",
            }

            def road_style(feature):
                road_type = feature["properties"].get("road_type", "Road")
                return {
                    "color": road_colours.get(road_type, "#64748b"),
                    "weight": 2.2 if road_type in {"Primary", "Secondary", "Trunk"} else 1.4,
                    "opacity": 0.82,
                }

            roads_layer = folium.GeoJson(
                road_data,
                name="Bengaluru roads",
                style_function=road_style,
                highlight_function=lambda feature: {
                    "color": "#f43f5e",
                    "weight": 5,
                    "opacity": 1.0,
                },
                tooltip=folium.GeoJsonTooltip(
                    fields=["road_name", "road_type"],
                    aliases=["Road", "Road class"],
                    sticky=True,
                ),
                popup=folium.GeoJsonPopup(
                    fields=[
                        "road_name",
                        "road_type",
                        "road_ref",
                        "osm_id",
                        "forecast_status",
                    ],
                    aliases=[
                        "Road",
                        "Road class",
                        "Road reference",
                        "OpenStreetMap way ID",
                        "Road-specific forecast",
                    ],
                    labels=True,
                    localize=False,
                ),
                smooth_factor=1.0,
            )
            roads_layer.add_to(road_map)
            folium.LayerControl(collapsed=True).add_to(road_map)

            selected_road = st.session_state.get("selected_road")
            if selected_road:
                folium.GeoJson(
                    {"type": "FeatureCollection", "features": [selected_road]},
                    name="Selected road",
                    style_function=lambda feature: {
                        "color": "#e11d48", "weight": 6, "opacity": 1.0
                    },
                    tooltip="Currently selected road",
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
                click_key = (round(float(clicked["lat"]), 6), round(float(clicked["lng"]), 6))
                if click_key != st.session_state.get("last_processed_map_click"):
                    st.session_state["last_processed_map_click"] = click_key
                    nearest = nearest_road_to_point(
                        road_data,
                        latitude=float(clicked["lat"]),
                        longitude=float(clicked["lng"]),
                        max_distance_m=45.0,
                    )
                    if nearest:
                        st.session_state["selected_road"] = nearest["feature"]
                        st.session_state["selected_road_distance_m"] = nearest["distance_m"]
                        st.rerun()
                    else:
                        st.info(
                            "No mapped road was found within 45 metres of that click. "
                            "Click directly on or closer to a road line."
                        )

            selected_road = st.session_state.get("selected_road")
            st.subheader("Selected road")
            if selected_road:
                props = selected_road.get("properties", {})
                left, right = st.columns([3, 1])
                with left:
                    st.markdown(f"**{props.get('road_name', 'Unnamed road')}**")
                    st.write(f"Road class: {props.get('road_type', 'Not tagged')}")
                    st.write(f"Reference: {props.get('road_ref', 'Not tagged')}")
                    st.write(f"OpenStreetMap way ID: {props.get('osm_id', 'Unavailable')}")
                    distance = st.session_state.get("selected_road_distance_m")
                    if distance is not None:
                        st.caption(f"Nearest mapped road segment: {distance:.1f} m from click")
                with right:
                    if st.button("Clear road selection", use_container_width=True):
                        st.session_state.pop("selected_road", None)
                        st.session_state.pop("selected_road_distance_m", None)
                        st.rerun()
                st.info(
                    "Road-specific prediction is not available yet. This panel will "
                    "display validated PM2.5/PM10 forecasts after the AI layer is "
                    "trained and evaluated. No pollution value is inferred from road "
                    "geometry or substituted from a nearby station."
                )
            else:
                st.info("Click a road on the map to populate this road-specific panel.")

            st.caption(
                "Map data © OpenStreetMap contributors, available under the "
                "[Open Database License (ODbL)](https://www.openstreetmap.org/copyright)."
            )
        else:
            st.error("The OpenStreetMap road service is temporarily unavailable.")
            st.warning(road_error)
            st.caption(
                "The CPCB station observations below remain available. "
                "You can retry the optional map later."
            )
            if st.button("Retry loading road network"):
                load_road_features.clear()
                st.rerun()


st.header("CPCB station observations and source-data audit")
with st.spinner("Loading CPCB station workbooks..."):
    observations, workbook_audit, workbook_previews = load_cpcb_observations(
        Path(__file__).resolve().parent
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

st.subheader("Workbook status")
st.dataframe(workbook_audit, use_container_width=True, hide_index=True)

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
