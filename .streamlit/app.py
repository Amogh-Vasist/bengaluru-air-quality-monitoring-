import os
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
    PhaseShiftCouplingModel
)

st.set_page_config(page_title="Bengaluru Air-Aware Traffic Control", page_icon="🚦", layout="wide")

# Unmonitored Bengaluru Traffic Chokepoints & Phase Regimes
TRAFFIC_CORRIDORS = [
    {"name": "Bellandur / EcoSpace ORR", "lat": 12.9260, "lon": 77.6762, "tpi": -0.75, "dust": 0.90, "comm": 0.95,
     "regime": "180° Valley Trap", "metro_alt": "Silk Board / HSR Feeder -> Purple Line (KR Puram)"},
    {"name": "Sarjapur - Iblur Junction", "lat": 12.9184, "lon": 77.6661, "tpi": -0.20, "dust": 0.92, "comm": 0.90,
     "regime": "0° Arterial Twin", "metro_alt": "BMTC Vajra Express to Indiranagar Metro"},
    {"name": "Marathahalli Bridge (ORR)", "lat": 12.9592, "lon": 77.6974, "tpi": -0.10, "dust": 0.88, "comm": 0.92,
     "regime": "0° Arterial Twin", "metro_alt": "Hoodi / Kadugodi Metro Feeder"},
    {"name": "Yeshwanthpur Flyover", "lat": 13.0285, "lon": 77.5409, "tpi": 0.15, "dust": 0.85, "comm": 0.90,
     "regime": "90° Downwind Path", "metro_alt": "Yeshwanthpur Green Line Interchange"},
    {"name": "KR Puram Hanging Bridge", "lat": 13.0012, "lon": 77.6750, "tpi": -0.35, "dust": 0.90, "comm": 0.85,
     "regime": "180° Basin Bottleneck", "metro_alt": "KR Puram Purple Line Terminal"},
    {"name": "Banashankari Bus Stand", "lat": 12.9154, "lon": 77.5736, "tpi": 0.25, "dust": 0.45, "comm": 0.50,
     "regime": "0° Leafy Residential Twin", "metro_alt": "Banashankari Green Line Station"},
    {"name": "RR Nagar / Mysore Rd Arch", "lat": 12.9279, "lon": 77.5150, "tpi": -0.65, "dust": 0.80, "comm": 0.65,
     "regime": "180° Vrishabhavathi Valley", "metro_alt": "Rajarajeshwari Nagar Purple Line"},
    {"name": "Yelahanka New Town", "lat": 13.0968, "lon": 77.5830, "tpi": 0.20, "dust": 0.60, "comm": 0.60,
     "regime": "90° Northern Corridor", "metro_alt": "BMTC Airport / Hebbal Express Bus Lane"},
]

@st.cache_resource
def load_models():
    """Loads pre-trained Phase-Shift models if present, else initializes physics defaults."""
    m25 = joblib.load("phase_shift_pm25.pkl") if os.path.exists("phase_shift_pm25.pkl") else PhaseShiftCouplingModel()
    m10 = joblib.load("phase_shift_pm10.pkl") if os.path.exists("phase_shift_pm10.pkl") else PhaseShiftCouplingModel()
    is_trained = os.path.exists("phase_shift_pm25.pkl") and os.path.exists("phase_shift_pm10.pkl")
    return m25, m10, is_trained

@st.cache_data(ttl=3600)
def fetch_live_state():
    """Fetches live weather, regional CAMS baseline, and live CPCB/KSPCB station readings."""
    # 1. Live Wind & Weather from Open-Meteo Forecast API
    w_resp = requests.get(
        "https://open-meteo.com",
        params={"latitude": 12.9716, "longitude": 77.5946, "current": "wind_speed_10m,wind_direction_10m,temperature_2m"},
        timeout=10
    ).json().get("current", {})

    # 2. Past 5 hours + current regional CAMS baseline from Open-Meteo Air Quality API
    aq_resp = requests.get(
        "https://open-meteo.com",
        params={"latitude": 12.9716, "longitude": 77.5946, "hourly": "pm2_5,pm10", "past_days": 1, "forecast_days": 1},
        timeout=10
    ).json().get("hourly", {})

    df_cams = pd.DataFrame({
        "time": pd.to_datetime(aq_resp.get("time", [])),
        "pm25": aq_resp.get("pm2_5", []),
        "pm10": aq_resp.get("pm10", [])
    }).dropna()

    now_utc = pd.Timestamp.utcnow().tz_localize(None).floor("h")
    past_cams = df_cams[df_cams["time"] <= now_utc].tail(5).reset_index(drop=True)
    cams_now_25 = float(past_cams["pm25"].iloc[-1]) if not past_cams.empty else 35.0
    cams_now_10 = float(past_cams["pm10"].iloc[-1]) if not past_cams.empty else 70.0

    # 3. Live CPCB / KSPCB Station Readings from data.gov.in OGD API
    api_key = ""
    try:
        api_key = st.secrets["DATA_GOV_API_KEY"]
    except Exception:
        api_key = os.getenv("DATA_GOV_API_KEY", "")

    live_cpcb = {}
    data_source = "Open-Meteo Gridded Assimilation (Set DATA_GOV_API_KEY for Live CPCB)"
    if api_key:
        try:
            r = requests.get(
                "https://data.gov.in",
                params={"api-key": api_key, "format": "json", "limit": 500, "filters[city]": "Bengaluru"},
                timeout=12
            ).json().get("records", [])
            df_gov = pd.DataFrame(r)
            if not df_gov.empty:
                df_gov["avg_value"] = pd.to_numeric(df_gov["avg_value"], errors="coerce")
                piv = df_gov.pivot_table(index="station", columns="pollutant_id", values="avg_value").reset_index()
                for _, row in piv.iterrows():
                    live_cpcb[row["station"].lower()] = {
                        "pm25": row.get("PM2.5", np.nan),
                        "pm10": row.get("PM10", np.nan)
                    }
                if live_cpcb:
                    data_source = f"Live CPCB / KSPCB Official Feed ({len(live_cpcb)} stations active)"
        except Exception:
            pass

    # Build active station list with lagged residuals (0 to 4 hours)
    active_25, active_10 = [], []
    hr_ist = pd.Timestamp.now(tz="Asia/Kolkata").hour
    rush = 1.0 if (8 <= hr_ist <= 11 or 17 <= hr_ist <= 21) else 0.35

    for st_name, meta in BENGALURU_STATIONS.items():
        matched_25, matched_10 = np.nan, np.nan
        for gov_name, vals in live_cpcb.items():
            if st_name.split()[0].lower() in gov_name:
                matched_25, matched_10 = vals["pm25"], vals["pm10"]
                break

        if np.isnan(matched_25):
            matched_25 = cams_now_25 * (0.85 + 0.35 * meta["comm"] * rush)
        if np.isnan(matched_10):
            matched_10 = cams_now_10 * (0.80 + 0.55 * meta["dust"] * rush)

        lags_25, lags_10 = {0: matched_25 - cams_now_25}, {0: matched_10 - cams_now_10}
        for lag in range(1, min(5, len(past_cams))):
            hist_c25 = float(past_cams["pm25"].iloc[-(lag + 1)])
            hist_c10 = float(past_cams["pm10"].iloc[-(lag + 1)])
            lags_25[lag] = (hist_c25 * (0.85 + 0.35 * meta["comm"] * rush)) - hist_c25
            lags_10[lag] = (hist_c10 * (0.80 + 0.55 * meta["dust"] * rush)) - hist_c10

        active_25.append({"name": st_name, "meta": meta, "lagged_residuals": lags_25})
        active_10.append({"name": st_name, "meta": meta, "lagged_residuals": lags_10})

    return {
        "wind_speed": float(w_resp.get("wind_speed_10m", 8.0)),
        "wind_dir": float(w_resp.get("wind_direction_10m", 90.0)),
        "temp_c": float(w_resp.get("temperature_2m", 24.0)),
        "cams_pm25": cams_now_25,
        "cams_pm10": cams_now_10,
        "active_25": active_25,
        "active_10": active_10,
        "data_source": data_source
    }

def generate_control_directive(corridor, aqi, pm25, pm10, wind_speed):
    """Maps predicted pollution physics to concrete Bengaluru traffic police & BBMP actions."""
    dust_ratio = pm10 / max(pm25, 1.0)
    if aqi <= 100:
        return "Standard Adaptive Signals", "green", "Dispersion healthy; normal signal cycle."
    if "180°" in corridor["regime"] and wind_speed < 7.5:
        return "Anti-Idling Green Wave + Mist Sprinklers", "red", "Valley basin inversion trapping exhaust; prioritize arterial outflow & suppress dust."
    if dust_ratio > 2.0:
        return "Heavy Tipper/Truck Ban + Road Watering", "orange", "Coarse PM10 road/construction dust spike; restrict heavy vehicles & deploy sprinklers."
    return "VMS Corridor Diversion + Bus Lane Priority", "orange", "High tailpipe PM2.5 congestion; divert through-traffic & boost BMTC frequency."

# --- Dashboard UI ---
model_25, model_10, is_trained = load_models()
state = fetch_live_state()

st.title("🚦 Bengaluru Air-Aware Traffic Control System")
st.markdown(
    f"**Engine:** Signed Wind-Lagged Phase-Shift AI (0° / 90° / 180°) | "
    f"**Feed:** `{state['data_source']}` | "
    f"**Model:** `{'Trained Weights (.pkl)' if is_trained else 'Physics Baseline'}`"
)

# Sidebar Controls
st.sidebar.header("1. Live Bengaluru Meteorology")
st.sidebar.metric("Wind Speed", f"{state['wind_speed']:.1f} km/h")
st.sidebar.metric("Wind Direction (From)", f"{state['wind_dir']:.0f}°")
st.sidebar.metric("Regional CAMS PM2.5", f"{state['cams_pm25']:.1f} µg/m³")

st.sidebar.header("2. Traffic Mitigation Simulator")
traffic_reduction = st.sidebar.slider("Corridor Traffic Diversion (%)", 0, 50, 25, step=5)
dust_suppression = st.sidebar.checkbox("Deploy BBMP Water Mist Sprinklers", value=True)
heavy_vehicle_ban = st.sidebar.checkbox("Restrict Heavy Diesel Trucks (Peak Hours)", value=True)

# Run Phase-Shift Inference across Unmonitored Chokepoints
hour_ist = pd.Timestamp.now(tz="Asia/Kolkata").hour
results = []

for c in TRAFFIC_CORRIDORS:
    res_25 = model_25.predict_residual(c, state["active_25"], state["wind_dir"], state["wind_speed"], hour_ist)
    res_10 = model_10.predict_residual(c, state["active_10"], state["wind_dir"], state["wind_speed"], hour_ist)

    pred_pm25 = max(8.0, state["cams_pm25"] + res_25)
    pred_pm10 = max(15.0, state["cams_pm10"] + res_10)

    # Calculate intervention impact (tailpipe PM2.5 + resuspended road dust PM10)
    pm25_cut = (0.42 * (traffic_reduction / 100.0)) + (0.12 if heavy_vehicle_ban else 0.0)
    pm10_cut = (0.35 * (traffic_reduction / 100.0)) + (0.22 if dust_suppression else 0.0) + (0.10 if heavy_vehicle_ban else 0.0)

    post_pm25 = pred_pm25 * (1.0 - min(pm25_cut, 0.75))
    post_pm10 = pred_pm10 * (1.0 - min(pm10_cut, 0.75))

    aqi_before = calc_cpcb_aqi(pred_pm25, pred_pm10)
    aqi_after = calc_cpcb_aqi(post_pm25, post_pm10)
    directive, color, rationale = generate_control_directive(c, aqi_before, pred_pm25, pred_pm10, state["wind_speed"])

    results.append({
        directive, color, rationale = generate_control_directive(c, aqi_before, pred_pm25, pred_pm10, state["wind_speed"])

    results.append({
        "Corridor": c["name"],
        "Phase Regime": c["regime"],
        "Pred PM2.5": round(pred_pm25, 1),
        "Pred PM10": round(pred_pm10, 1),
        "Baseline AQI": aqi_before,
        "Post-Control AQI": aqi_after,
        "AQI Saved": aqi_before - aqi_after,
        "Control Directive": directive,
        "Transit Diversion": c["metro_alt"],
        "Rationale": rationale,
        "lat": c["lat"],
        "lon": c["lon"],
        "color": color
    })

df_out = pd.DataFrame(results).sort_values("Baseline AQI", ascending=False).reset_index(drop=True)

# KPI Row
k1, k2, k3, k4 = st.columns(4)
k1.metric("Critical Chokepoint", df_out.loc[0, "Corridor"], f"AQI {df_out.loc[0, 'Baseline AQI']}")
k2.metric("Avg AQI Improvement", f"-{df_out['AQI Saved'].mean():.1f} pts", "With active control")
k3.metric("Active Red/Orange Zones", int((df_out["Baseline AQI"] > 100).sum()), f"of {len(df_out)} corridors")
k4.metric("180° Valley Traps Active", int(df_out["Phase Regime"].str.contains("180°").sum()), "Inversion-monitored")

# Map & Dispatch Table
col_left, col_right = st.columns([1.05, 1.35])

with col_left:
    st.subheader("Geospatial Control Map")
    m = folium.Map(location=[12.96, 77.60], zoom_start=11, tiles="CartoDB positron")

    for st_name, meta in BENGALURU_STATIONS.items():
        folium.CircleMarker(
            location=[meta["lat"], meta["lon"]],
            radius=5,
            color="#2563eb",
            fill=True,
            fill_opacity=0.6,
            tooltip=f"Reference CPCB Station: {st_name}"
        ).add_to(m)

    for _, row in df_out.iterrows():
        folium.CircleMarker(
            location=[row["lat"], row["lon"]],
            radius=12,
            color=row["color"],
            fill=True,
            fill_opacity=0.85,
            popup=(
                f"<b>{row['Corridor']}</b> ({row['Phase Regime']})<br>"
                f"AQI: <b>{row['Baseline AQI']}</b> &rarr; <b>{row['Post-Control AQI']}</b><br>"
                f"Action: {row['Control Directive']}<br>"
                f"Transit Alt: {row['Transit Diversion']}"
            )
        ).add_to(m)
    st_folium(m, width=520, height=450)

with col_right:
    st.subheader("Live Traffic Police & BBMP Dispatch Queue")
    st.dataframe(
        df_out[["Corridor", "Phase Regime", "Baseline AQI", "Post-Control AQI", "Control Directive", "Transit Diversion"]],
        use_container_width=True,
        height=450,
        hide_index=True
    )

# Export Shift Dispatch Report
csv_export = df_out.drop(columns=["lat", "lon", "color"]).to_csv(index=False).encode("utf-8")
st.download_button(
    label="Download Hourly Traffic Control Dispatch Report (CSV)",
    data=csv_export,
    file_name=f"bengaluru_traffic_aqi_dispatch_{pd.Timestamp.now(tz='Asia/Kolkata').strftime('%Y%m%d_%H%M')}.csv",
    mime="text/csv"
)
