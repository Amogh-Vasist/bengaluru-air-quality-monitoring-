
import os
import re
from pathlib import Path

import joblib
import requests
import numpy as np
import pandas as pd
import streamlit as st
import folium
from streamlit_folium import st_folium

from spatial_features import (
    BENGALURU_STATIONS,
    calc_cpcb_aqi,
    PhaseShiftCouplingModel,
)


# ---------------------------------------------------------
# PAGE CONFIGURATION
# ---------------------------------------------------------

st.set_page_config(
    page_title="Bengaluru Air-Aware Traffic Control",
    page_icon="🚦",
    layout="wide",
)

CENTRE_LAT = 12.9716
CENTRE_LON = 77.5946

DATA_GOV_RESOURCE_ID = "3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69"

WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
AIR_QUALITY_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
DATA_GOV_URL = (
    f"https://api.data.gov.in/resource/{DATA_GOV_RESOURCE_ID}"
)


# ---------------------------------------------------------
# TRAFFIC CORRIDORS
# ---------------------------------------------------------

TRAFFIC_CORRIDORS = [
    {
        "name": "Bellandur / EcoSpace ORR",
        "lat": 12.9260,
        "lon": 77.6762,
        "tpi": -0.75,
        "dust": 0.90,
        "comm": 0.95,
        "regime": "180° Valley Trap",
        "metro_alt": "Silk Board / HSR Feeder -> Purple Line (KR Puram)",
    },
    {
        "name": "Sarjapur - Iblur Junction",
        "lat": 12.9184,
        "lon": 77.6661,
        "tpi": -0.20,
        "dust": 0.92,
        "comm": 0.90,
        "regime": "0° Arterial Twin",
        "metro_alt": "BMTC Vajra Express to Indiranagar Metro",
    },
    {
        "name": "Marathahalli Bridge (ORR)",
        "lat": 12.9592,
        "lon": 77.6974,
        "tpi": -0.10,
        "dust": 0.88,
        "comm": 0.92,
        "regime": "0° Arterial Twin",
        "metro_alt": "Hoodi / Kadugodi Metro Feeder",
    },
    {
        "name": "Yeshwanthpur Flyover",
        "lat": 13.0285,
        "lon": 77.5409,
        "tpi": 0.15,
        "dust": 0.85,
        "comm": 0.90,
        "regime": "90° Downwind Path",
        "metro_alt": "Yeshwanthpur Green Line Interchange",
    },
    {
        "name": "KR Puram Hanging Bridge",
        "lat": 13.0012,
        "lon": 77.6750,
        "tpi": -0.35,
        "dust": 0.90,
        "comm": 0.85,
        "regime": "180° Basin Bottleneck",
        "metro_alt": "KR Puram Purple Line Terminal",
    },
    {
        "name": "Banashankari Bus Stand",
        "lat": 12.9154,
        "lon": 77.5736,
        "tpi": 0.25,
        "dust": 0.45,
        "comm": 0.50,
        "regime": "0° Leafy Residential Twin",
        "metro_alt": "Banashankari Green Line Station",
    },
    {
        "name": "RR Nagar / Mysore Rd Arch",
        "lat": 12.9279,
        "lon": 77.5150,
        "tpi": -0.65,
        "dust": 0.80,
        "comm": 0.65,
        "regime": "180° Vrishabhavathi Valley",
        "metro_alt": "Rajarajeshwari Nagar Purple Line",
    },
    {
        "name": "Yelahanka New Town",
        "lat": 13.0968,
        "lon": 77.5830,
        "tpi": 0.20,
        "dust": 0.60,
        "comm": 0.60,
        "regime": "90° Northern Corridor",
        "metro_alt": "BMTC Airport / Hebbal Express Bus Lane",
    },
]


# ---------------------------------------------------------
# HELPERS
# ---------------------------------------------------------

def safe_float(value, default=None):
    """Convert a value to float without raising an exception."""
    try:
        result = float(value)
        if np.isfinite(result):
            return result
    except (TypeError, ValueError):
        pass

    return default


def normalise_station_name(name):
    """Normalise station names for reliable matching."""
    name = str(name).lower()
    name = re.sub(r"[^a-z0-9]+", " ", name)
    return " ".join(name.split())


def match_station_name(reference_name, government_name):
    """
    Match station names conservatively.

    Avoids matching stations only because their first word is the same.
    """
    reference = normalise_station_name(reference_name)
    government = normalise_station_name(government_name)

    if not reference or not government:
        return False

    if reference == government:
        return True

    # Permit one full station name to be contained in the other.
    # This handles suffixes such as ", Bengaluru - CPCB".
    if len(reference) >= 8 and reference in government:
        return True

    if len(government) >= 8 and government in reference:
        return True

    return False


def get_data_gov_api_key():
    """Read the data.gov.in API key from Streamlit secrets or environment."""
    try:
        key = st.secrets.get("DATA_GOV_API_KEY", "")
        if key:
            return str(key).strip()
    except Exception:
        pass

    return os.getenv("DATA_GOV_API_KEY", "").strip()


# ---------------------------------------------------------
# OPEN-METEO WEATHER AND AIR QUALITY
# ---------------------------------------------------------

@st.cache_data(ttl=900, show_spinner=False)
def fetch_open_meteo():
    """
    Fetch Bengaluru weather and regional gridded PM2.5 / PM10.

    Open-Meteo values are regional model data, not CPCB station readings.
    """

    session = requests.Session()

    weather_params = {
        "latitude": CENTRE_LAT,
        "longitude": CENTRE_LON,
        "current": (
            "wind_speed_10m,"
            "wind_direction_10m,"
            "temperature_2m"
        ),
        "timezone": "Asia/Kolkata",
    }

    weather_response = session.get(
        WEATHER_URL,
        params=weather_params,
        timeout=20,
    )
    weather_response.raise_for_status()

    weather_json = weather_response.json()
    current_weather = weather_json.get("current", {})

    air_params = {
        "latitude": CENTRE_LAT,
        "longitude": CENTRE_LON,
        "hourly": "pm2_5,pm10",
        "past_days": 1,
        "forecast_days": 1,
        "timezone": "Asia/Kolkata",
    }

    air_response = session.get(
        AIR_QUALITY_URL,
        params=air_params,
        timeout=20,
    )
    air_response.raise_for_status()

    air_json = air_response.json()
    hourly = air_json.get("hourly", {})

    times = hourly.get("time", [])
    pm25_values = hourly.get("pm2_5", [])
    pm10_values = hourly.get("pm10", [])

    if not times or not pm25_values or not pm10_values:
        raise ValueError("Open-Meteo returned no hourly PM data.")

    df = pd.DataFrame({
        "time": pd.to_datetime(times, errors="coerce"),
        "pm25": pd.to_numeric(pm25_values, errors="coerce"),
        "pm10": pd.to_numeric(pm10_values, errors="coerce"),
    }).dropna()

    if df.empty:
        raise ValueError("No valid PM2.5 or PM10 observations returned.")

    now_local = pd.Timestamp.now(tz="Asia/Kolkata").tz_localize(None)
    past_data = df[df["time"] <= now_local].tail(5)

    if past_data.empty:
        # If the API's latest timestamp is slightly ahead of the local
        # clock, use its nearest available record rather than crashing.
        past_data = df.head(1)

    latest = past_data.iloc[-1]

    wind_speed = safe_float(
        current_weather.get("wind_speed_10m"),
        8.0,
    )

    wind_direction = safe_float(
        current_weather.get("wind_direction_10m"),
        90.0,
    )

    temperature = safe_float(
        current_weather.get("temperature_2m"),
        24.0,
    )

    return {
        "wind_speed": wind_speed,
        "wind_dir": wind_direction,
        "temp_c": temperature,
        "cams_pm25": float(latest["pm25"]),
        "cams_pm10": float(latest["pm10"]),
        "past_cams": past_data.reset_index(drop=True),
        "weather_fallback": (
            current_weather.get("wind_speed_10m") is None
            or current_weather.get("wind_direction_10m") is None
        ),
    }


# ---------------------------------------------------------
# DATA.GOV.IN CPCB / KSPCB FEED
# ---------------------------------------------------------

@st.cache_data(ttl=900, show_spinner=False)
def fetch_cpcb_readings(api_key):
    """
    Fetch real-time Bengaluru station pollutant readings.

    Expected dataset fields:
    station, pollutant_id, pollutant_avg, last_update.

    Returns:
        Dictionary keyed by station name.
    """

    if not api_key:
        return {}, "DATA_GOV_API_KEY not configured"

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
            timeout=20,
        )
        response.raise_for_status()

        payload = response.json()
        records = payload.get("records", [])

        if not records:
            return {}, "Government feed returned no Bengaluru records"

        df = pd.DataFrame(records)

        required = {
            "station",
            "pollutant_id",
            "pollutant_avg",
        }

        if not required.issubset(df.columns):
            return {}, (
                "Government feed schema did not contain the expected "
                "station, pollutant_id and pollutant_avg fields"
            )

        df["pollutant_avg"] = pd.to_numeric(
            df["pollutant_avg"],
            errors="coerce",
        )

        df = df.dropna(
            subset=["station", "pollutant_id", "pollutant_avg"]
        )

        df["pollutant_id"] = (
            df["pollutant_id"].astype(str).str.upper().str.strip()
        )

        df["station"] = df["station"].astype(str).str.strip()

        if "last_update" in df.columns:
            df["parsed_update"] = pd.to_datetime(
                df["last_update"],
                format="%d-%m-%Y %H:%M:%S",
                errors="coerce",
            )

            # Retain the newest observation for each station/pollutant.
            df = df.sort_values(
                "parsed_update",
                na_position="first",
            )

        output = {}

        for station_name, group in df.groupby("station"):
            values = {}

            for pollutant in ("PM2.5", "PM10"):
                pollutant_rows = group[
                    group["pollutant_id"] == pollutant
                ]

                if not pollutant_rows.empty:
                    values[
                        "pm25" if pollutant == "PM2.5" else "pm10"
                    ] = float(
                        pollutant_rows.iloc[-1]["pollutant_avg"]
                    )

            if values:
                output[station_name] = values

        return output, "CPCB/KSPCB data.gov.in API"

    except requests.RequestException as exc:
        # Never display the raw exception: requests includes the full URL,
        # which contains the data.gov.in API key in its query string.
        response = getattr(exc, "response", None)
        status_code = getattr(response, "status_code", None)

        if status_code is not None:
            return {}, (
                f"Government API returned HTTP {status_code}. "
                "Check the resource, API key permissions and request parameters."
            )

        if isinstance(exc, requests.exceptions.ConnectionError):
            return {}, (
                "Could not establish a connection to api.data.gov.in. "
                "This is a network/server reachability issue, not proof of an "
                "invalid API key. Regional Open-Meteo estimates remain in use."
            )

        if isinstance(exc, requests.exceptions.Timeout):
            return {}, (
                "The government API request timed out. "
                "Regional Open-Meteo estimates remain in use."
            )

        return {}, (
            f"Government API request failed ({type(exc).__name__}). "
            "Sensitive request details have been hidden."
        )

    except (ValueError, KeyError, TypeError) as exc:
        return {}, f"Government API response error: {exc}"


# ---------------------------------------------------------
# BUILD MODEL INPUTS
# ---------------------------------------------------------

def build_active_station_data(
    cams_pm25,
    cams_pm10,
    cpcb_readings,
):
    """
    Build active stations using actual matched government readings only.

    No synthetic station measurements are generated here.
    """

    active_25 = []
    active_10 = []

    matched_station_names = []

    for station_name, metadata in BENGALURU_STATIONS.items():

        matched_values = None
        matched_government_name = None

        for government_name, values in cpcb_readings.items():
            if match_station_name(station_name, government_name):
                matched_values = values
                matched_government_name = government_name
                break

        if matched_values is None:
            continue

        station_pm25 = safe_float(matched_values.get("pm25"))
        station_pm10 = safe_float(matched_values.get("pm10"))

        if station_pm25 is not None:
            active_25.append({
                "name": station_name,
                "meta": metadata,
                "lagged_residuals": {
                    0: station_pm25 - cams_pm25
                },
            })

        if station_pm10 is not None:
            active_10.append({
                "name": station_name,
                "meta": metadata,
                "lagged_residuals": {
                    0: station_pm10 - cams_pm10
                },
            })

        if station_pm25 is not None or station_pm10 is not None:
            matched_station_names.append(
                f"{station_name} ({matched_government_name})"
            )

    return active_25, active_10, matched_station_names


# ---------------------------------------------------------
# LOAD TRAINED MODELS
# ---------------------------------------------------------

@st.cache_resource
def load_models():
    """Load compatible seven-feature phase-shift model files."""

    model_25 = PhaseShiftCouplingModel()
    model_10 = PhaseShiftCouplingModel()

    trained_25 = False
    trained_10 = False
    warnings_list = []

    model_files = [
        (Path(__file__).resolve().parent / "phase_shift_pm25.pkl", "pm25"),
        (Path(__file__).resolve().parent / "phase_shift_pm10.pkl", "pm10"),
    ]

    for model_path, pollutant in model_files:
        if not model_path.is_file():
            warnings_list.append(
                f"{model_path.name} not found; using baseline weights."
            )
            continue

        try:
            loaded = joblib.load(model_path)

            # Accept the model object, a metadata bundle, or a theta vector.
            if isinstance(loaded, PhaseShiftCouplingModel):
                candidate = loaded
            elif isinstance(loaded, dict) and "model" in loaded:
                candidate = loaded["model"]
            elif isinstance(loaded, dict) and "theta" in loaded:
                candidate = PhaseShiftCouplingModel(loaded["theta"])
            else:
                candidate = PhaseShiftCouplingModel(loaded)

            if not isinstance(candidate, PhaseShiftCouplingModel):
                raise TypeError("Saved artifact is not a PhaseShiftCouplingModel.")

            if candidate.theta.shape != (PhaseShiftCouplingModel.N_FEATURES,):
                raise ValueError("Saved model has an incompatible feature count.")

            if pollutant == "pm25":
                model_25 = candidate
                trained_25 = True
            else:
                model_10 = candidate
                trained_10 = True

        except Exception as exc:
            warnings_list.append(
                f"Could not load {model_path.name}: {exc}. "
                "Using baseline weights."
            )

    return (
        model_25,
        model_10,
        trained_25 and trained_10,
        warnings_list,
    )


# ---------------------------------------------------------
# TRAFFIC CONTROL DIRECTIVES
# ---------------------------------------------------------

def generate_control_directive(
    corridor,
    aqi,
    pm25,
    pm10,
    wind_speed,
):
    """Generate a proposed traffic-management directive."""

    dust_ratio = pm10 / max(pm25, 1.0)

    if aqi is None:
        return (
            "Data Review Required",
            "gray",
            "Insufficient particulate data for an AQI-based directive.",
        )

    if aqi <= 100:
        return (
            "Standard Adaptive Signals",
            "green",
            "Indicative particulate AQI is below 101; continue monitoring.",
        )

    if "180°" in corridor["regime"] and wind_speed < 7.5:
        return (
            "Anti-Idling Green Wave + Mist Sprinklers",
            "red",
            "Potential basin trapping with low wind; prioritise arterial flow "
            "and dust suppression.",
        )

    if dust_ratio > 2.0:
        return (
            "Heavy Tipper/Truck Review + Road Watering",
            "orange",
            "PM10 is elevated relative to PM2.5; review dust sources and "
            "heavy-vehicle movement.",
        )

    return (
        "VMS Corridor Diversion + Bus Priority",
        "orange",
        "Elevated particulate estimate; consider diversion and public "
        "transport priority.",
    )


# ---------------------------------------------------------
# FETCH DATA
# ---------------------------------------------------------

st.title("🚦 Bengaluru Air-Aware Traffic Control System")

with st.spinner("Fetching Bengaluru weather and air-quality data..."):
    try:
        open_meteo = fetch_open_meteo()
    except Exception as exc:
        st.error(
            "Unable to retrieve the regional Open-Meteo baseline. "
            "The dashboard cannot calculate corridor estimates without "
            "a baseline."
        )
        st.exception(exc)
        st.stop()

api_key = get_data_gov_api_key()

with st.spinner("Checking the CPCB/KSPCB government station feed..."):
    cpcb_readings, cpcb_status = fetch_cpcb_readings(api_key)

(
    active_25,
    active_10,
    matched_stations,
) = build_active_station_data(
    open_meteo["cams_pm25"],
    open_meteo["cams_pm10"],
    cpcb_readings,
)

(
    model_25,
    model_10,
    is_trained,
    model_warnings,
) = load_models()


if matched_stations:
    feed_label = (
        f"Government station feed: {len(matched_stations)} "
        "reference station(s) matched"
    )
else:
    feed_label = (
        "Open-Meteo regional baseline only; no matched government "
        "station readings"
    )


st.markdown(
    "**Engine:** Seven-feature signed wind-lagged phase-shift coupling "
    "(0° / 90° / 180°)"
)

st.caption(f"Data status: {feed_label}")

if not matched_stations:
    st.warning(
        "No government station observations were matched to your "
        "14 reference stations. The model is currently using the "
        "regional Open-Meteo baseline without station residual corrections. "
        f"Feed detail: {cpcb_status}"
    )

if model_warnings:
    with st.expander("Model loading information"):
        for warning in model_warnings:
            st.warning(warning)

if open_meteo["weather_fallback"]:
    st.warning(
        "Some weather fields were unavailable. Default wind values "
        "are being used for the phase-shift calculation."
    )


# ---------------------------------------------------------
# SIDEBAR
# ---------------------------------------------------------

st.sidebar.header("1. Live Bengaluru Meteorology")

st.sidebar.metric(
    "Wind Speed",
    f"{open_meteo['wind_speed']:.1f} km/h",
)

st.sidebar.metric(
    "Wind Direction (From)",
    f"{open_meteo['wind_dir']:.0f}°",
)

st.sidebar.metric(
    "Temperature",
    f"{open_meteo['temp_c']:.1f} °C",
)

st.sidebar.metric(
    "Regional PM2.5",
    f"{open_meteo['cams_pm25']:.1f} µg/m³",
)

st.sidebar.metric(
    "Regional PM10",
    f"{open_meteo['cams_pm10']:.1f} µg/m³",
)

st.sidebar.caption(
    "Regional PM values are Open-Meteo gridded estimates, "
    "not direct CPCB station observations."
)

st.sidebar.header("2. Traffic Mitigation Simulator")

traffic_reduction = st.sidebar.slider(
    "Corridor Traffic Diversion (%)",
    min_value=0,
    max_value=50,
    value=25,
    step=5,
)

dust_suppression = st.sidebar.checkbox(
    "Deploy BBMP Water Mist Sprinklers",
    value=True,
)

heavy_vehicle_ban = st.sidebar.checkbox(
    "Restrict Heavy Diesel Trucks (Peak Hours)",
    value=True,
)


# ---------------------------------------------------------
# PHASE-SHIFT INFERENCE
# ---------------------------------------------------------

hour_ist = pd.Timestamp.now(
    tz="Asia/Kolkata"
).hour

results = []

for corridor in TRAFFIC_CORRIDORS:

    residual_25 = model_25.predict_residual(
        corridor,
        active_25,
        open_meteo["wind_dir"],
        open_meteo["wind_speed"],
        hour_ist,
    )

    residual_10 = model_10.predict_residual(
        corridor,
        active_10,
        open_meteo["wind_dir"],
        open_meteo["wind_speed"],
        hour_ist,
    )

    predicted_pm25 = max(
        0.0,
        open_meteo["cams_pm25"] + residual_25,
    )

    predicted_pm10 = max(
        0.0,
        open_meteo["cams_pm10"] + residual_10,
    )

    # Scenario assumptions for the mitigation simulator.
    # These are illustrative factors, not measured intervention effects.
    pm25_cut = (
        0.42 * (traffic_reduction / 100.0)
        + (0.12 if heavy_vehicle_ban else 0.0)
    )

    pm10_cut = (
        0.35 * (traffic_reduction / 100.0)
        + (0.22 if dust_suppression else 0.0)
        + (0.10 if heavy_vehicle_ban else 0.0)
    )

    post_pm25 = predicted_pm25 * (
        1.0 - min(pm25_cut, 0.75)
    )

    post_pm10 = predicted_pm10 * (
        1.0 - min(pm10_cut, 0.75)
    )

    aqi_before = calc_cpcb_aqi(
        predicted_pm25,
        predicted_pm10,
    )

    aqi_after = calc_cpcb_aqi(
        post_pm25,
        post_pm10,
    )

    if aqi_before is not None and aqi_after is not None:
        aqi_saved = aqi_before - aqi_after
    else:
        aqi_saved = None

    directive, color, rationale = generate_control_directive(
        corridor,
        aqi_before,
        predicted_pm25,
        predicted_pm10,
        open_meteo["wind_speed"],
    )

    results.append({
        "Corridor": corridor["name"],
        "Phase Regime": corridor["regime"],
        "Pred PM2.5": round(predicted_pm25, 1),
        "Pred PM10": round(predicted_pm10, 1),
        "Baseline AQI": aqi_before,
        "Post-Control AQI": aqi_after,
        "AQI Saved": aqi_saved,
        "Control Directive": directive,
        "Transit Diversion": corridor["metro_alt"],
        "Rationale": rationale,
        "lat": corridor["lat"],
        "lon": corridor["lon"],
        "color": color,
    })


df_out = pd.DataFrame(results)

df_out = df_out.sort_values(
    "Baseline AQI",
    ascending=False,
    na_position="last",
).reset_index(drop=True)


# ---------------------------------------------------------
# KPI ROW
# ---------------------------------------------------------

st.subheader("Bengaluru Corridor Overview")

k1, k2, k3, k4 = st.columns(4)

if not df_out.empty and pd.notna(df_out.loc[0, "Baseline AQI"]):
    k1.metric(
        "Highest Estimated Corridor",
        df_out.loc[0, "Corridor"],
        f"Indicative AQI {df_out.loc[0, 'Baseline AQI']}",
    )
else:
    k1.metric("Highest Estimated Corridor", "Unavailable")

valid_savings = df_out["AQI Saved"].dropna()

if not valid_savings.empty:
    k2.metric(
        "Average Scenario AQI Change",
        f"{valid_savings.mean():.1f} points",
        "Illustrative simulator output",
    )
else:
    k2.metric("Average Scenario AQI Change", "Unavailable")

valid_aqi = df_out["Baseline AQI"].dropna()

if not valid_aqi.empty:
    k3.metric(
        "Corridors Above Indicative AQI 100",
        int((valid_aqi > 100).sum()),
        f"of {len(df_out)} corridors",
    )
else:
    k3.metric("Corridors Above Indicative AQI 100", "Unavailable")

k4.metric(
    "Matched Government Stations",
    len(matched_stations),
    f"of {len(BENGALURU_STATIONS)} reference stations",
)


# ---------------------------------------------------------
# MAP AND DISPATCH TABLE
# ---------------------------------------------------------

col_left, col_right = st.columns([1.05, 1.35])

with col_left:

    st.subheader("Geospatial Control Map")

    map_object = folium.Map(
        location=[12.96, 77.60],
        zoom_start=11,
        tiles="OpenStreetMap",
    )

    # Reference station metadata points.
    for station_name, metadata in BENGALURU_STATIONS.items():

        folium.CircleMarker(
            location=[
                metadata["lat"],
                metadata["lon"],
            ],
            radius=5,
            color="#2563eb",
            fill=True,
            fill_color="#2563eb",
            fill_opacity=0.6,
            tooltip=f"Station reference: {station_name}",
        ).add_to(map_object)

    # Traffic corridor estimates.
    for _, row in df_out.iterrows():

        aqi_text = (
            str(row["Baseline AQI"])
            if pd.notna(row["Baseline AQI"])
            else "Unavailable"
        )

        post_text = (
            str(row["Post-Control AQI"])
            if pd.notna(row["Post-Control AQI"])
            else "Unavailable"
        )

        popup_html = (
            f"<b>{row['Corridor']}</b><br>"
            f"{row['Phase Regime']}<br>"
            f"Indicative particulate AQI: "
            f"<b>{aqi_text}</b> → <b>{post_text}</b><br>"
            f"Action: {row['Control Directive']}<br>"
            f"Transit alternative: {row['Transit Diversion']}"
        )

        folium.CircleMarker(
            location=[
                row["lat"],
                row["lon"],
            ],
            radius=12,
            color=row["color"],
            fill=True,
            fill_color=row["color"],
            fill_opacity=0.85,
            popup=folium.Popup(
                popup_html,
                max_width=350,
            ),
            tooltip=row["Corridor"],
        ).add_to(map_object)

    st_folium(
        map_object,
        width=None,
        height=480,
        use_container_width=True,
    )


with col_right:

    st.subheader("Traffic Police & BBMP Dispatch Queue")

    display_columns = [
        "Corridor",
        "Phase Regime",
        "Baseline AQI",
        "Post-Control AQI",
        "Control Directive",
        "Transit Diversion",
    ]

    st.dataframe(
        df_out[display_columns],
        use_container_width=True,
        height=480,
        hide_index=True,
    )


# ---------------------------------------------------------
# DATA SOURCE AND MODEL NOTES
# ---------------------------------------------------------

with st.expander("Data sources, model status and interpretation"):

    st.markdown("**Regional air-quality baseline**")
    st.write(
        "Open-Meteo Air Quality API: regional gridded PM2.5 and PM10. "
        "These are model-derived values, not direct station measurements."
    )

    st.markdown("**Weather**")
    st.write(
        "Open-Meteo Forecast API: wind speed, wind direction and temperature."
    )

    st.markdown("**Government station observations**")
    st.write(
        f"data.gov.in resource: {DATA_GOV_RESOURCE_ID}"
    )
    st.write(f"Feed status: {cpcb_status}")

    if matched_stations:
        st.write("Matched station names:")
        for station in matched_stations:
            st.write(f"- {station}")

    st.markdown("**Phase-shift model**")
    st.write(
        "The dashboard uses your seven-feature signed wind-lagged "
        "coupling model. If a trained model file is missing or invalid, "
        "the default physics parameters are used."
    )

    st.write(
        "PM-only indicative AQI is calculated from PM2.5 and PM10. "
        "It is not a complete official CPCB AQI."
    )

    st.write(
        "The mitigation simulator uses illustrative reduction factors. "
        "Its post-control values are scenarios, not measured outcomes."
    )


# ---------------------------------------------------------
# CSV EXPORT
# ---------------------------------------------------------

st.subheader("Export Dispatch Report")

export_columns = [
    "Corridor",
    "Phase Regime",
    "Pred PM2.5",
    "Pred PM10",
    "Baseline AQI",
    "Post-Control AQI",
    "AQI Saved",
    "Control Directive",
    "Transit Diversion",
    "Rationale",
]

csv_export = df_out[export_columns].to_csv(
    index=False,
).encode("utf-8")

st.download_button(
    label="Download Hourly Traffic Control Dispatch Report (CSV)",
    data=csv_export,
    file_name=(
        "bengaluru_traffic_aqi_dispatch_"
        f"{pd.Timestamp.now(tz='Asia/Kolkata').strftime('%Y%m%d_%H%M')}.csv"
    ),
    mime="text/csv",
    use_container_width=True,
)


st.caption(
    "Research prototype: corridor estimates and traffic interventions "
    "are decision-support simulations, not official monitoring results "
    "or autonomous traffic-control instructions."
)
