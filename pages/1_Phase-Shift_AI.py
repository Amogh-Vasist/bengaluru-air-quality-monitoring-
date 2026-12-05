"""Visible Phase-Shift AI model status and methodology page."""
import streamlit as st

st.set_page_config(
    page_title="Phase-Shift AI | Bengaluru Air Quality",
    page_icon="🧠",
    layout="wide",
)

st.title("🧠 Phase-Shift AI Model")
st.caption(
    "A transparent view of the Bengaluru station-level forecasting model: "
    "what is implemented, what is still blocked, and what evidence is needed "
    "before forecasts can be shown."
)

st.warning(
    "No validated forecasts are available yet. This page deliberately shows "
    "model readiness and methodology—not invented predictions, sample metrics, "
    "or placeholder AQI values."
)

st.header("Model status")
c1, c2, c3, c4 = st.columns(4)
c1.metric("CPCB workbooks", "8", help="Eight station workbooks are currently in the repository.")
c2.metric("Spatial graph nodes", "6", help="Six stations have candidate Government OGD coordinate records.")
c3.metric("Forecast horizons designed", "1h · 6h · 24h")
c4.metric("Validated forecasts", "0")

st.subheader("What the model does")
st.markdown(
    """
    Phase-Shift V1 is a **station-level residual-coupling model**. It first
    establishes a local baseline for a target station, then tests whether
    delayed residual patterns at other stations improve that baseline.

    The current offline evaluator estimates candidate time lags from the
    training period only and fits regularised coupling weights. It compares
    the spatial correction against a persistence baseline on a later
    chronological holdout.
    """
)

st.latex(
    r"\hat y_{j,t+h}=b_{j,t+h}+"
    r"\sum_{i\ne j} w_{ij,h}\,r_{i,t+h-L_{ij}}"
)
st.caption(
    "j = target station; i = source station; b = local baseline; "
    "r = source-station residual; L = estimated lag; w = fitted coupling. "
    "A source residual is used only when it would have been available at "
    "the forecast issue time."
)

st.subheader("Implementation map")
st.markdown(
    """
    | Component | Current state | Meaning |
    |---|---|---|
    | CPCB workbook ingestion | Implemented | Reads the eight committed station workbooks |
    | Data-quality checks | Implemented | Reports gaps, duplicates, invalid timestamps and values |
    | Six-node spatial graph | Implemented | Geometry is prepared for six candidate station locations |
    | Local baseline benchmarks | Implemented in code | Persistence and 24-hour seasonal-naive comparisons |
    | Phase-Shift offline evaluator | Implemented in code | Training-fold lag estimation and regularised residual coupling |
    | CPCB experiment run | **Not run** | Source metadata must be confirmed first |
    | Live station forecasts | **Not available** | Requires a completed, reviewed held-out evaluation |
    | Road-level forecasts | **Not available** | Requires validated station forecasts and a separate spatial downscaling evaluation |
    """
)

st.subheader("Data and station coverage")
left, right = st.columns(2)
with left:
    st.markdown("**CPCB workbooks currently present**")
    st.write(
        "Bapuji Nagar · BTM Layout · Hebbal · Hombegowda Nagar · "
        "Jayanagar · Jigani · Peenya · Silk Board"
    )
    st.markdown("**Spatial graph currently configured**")
    st.write(
        "Bapuji Nagar · BTM Layout · Hebbal · Jayanagar 5th Block · "
        "Jigani · Silk Board"
    )
with right:
    st.markdown("**Spatial identity still unresolved**")
    st.write(
        "- Peenya: supplied candidate coordinate record does not yet match "
        "the workbook station identity/operator."
    )
    st.write(
        "- Hombegowda Nagar: no matching coordinate was present in the "
        "supplied Government OGD station table."
    )
    st.markdown("**Measurement source boundary**")
    st.write(
        "CPCB workbooks are the only air-quality measurement source. "
        "No external pollution feed, synthetic observations, or nearby-station "
        "substitution is used."
    )

st.subheader("What must be confirmed before the first experiment")
gates = [
    (
        "Source timezone",
        "The workbook timestamps are parsed as supplied. Excel date/time cells "
        "do not establish a timezone.",
    ),
    (
        "Workbook export aggregation",
        "The export interval must be documented; timestamp spacing alone does "
        "not prove the instrument sampling interval.",
    ),
    (
        "PM value semantics and units",
        "Confirm whether PM2.5/PM10 cells are hourly concentrations or already "
        "running averages, and confirm their units. Do not average rolling "
        "averages a second time.",
    ),
    (
        "Data-quality review",
        "Resolve conflicting duplicate rows and review invalid, non-numeric, "
        "negative, or otherwise suspect source rows against the original CPCB files.",
    ),
]
for title, detail in gates:
    with st.container(border=True):
        st.markdown(f"**{title}**")
        st.write(detail)

st.subheader("How success will be judged")
st.markdown(
    """
    - Use a chronological holdout; never randomly mix future observations into training.
    - Compare Phase-Shift with persistence on the **same target timestamps**.
    - Report MAE, RMSE, evaluation coverage, and station/pollutant/horizon breakdowns.
    - Publish a spatial correction only if it improves the baseline on held-out data.
    - Keep uncertain or unsupported forecasts unavailable rather than filling gaps.
    """
)

st.info(
    "Next milestone: verify the CPCB export metadata, run the guarded offline "
    "experiment, inspect the held-out results, and only then decide whether "
    "any forecast should be exposed in the main dashboard."
)

st.caption(
    "Phase-Shift V1 is an experimental station-level model. Estimated "
    "cross-station lags are predictive associations, not proof of atmospheric "
    "transport or causality. Road-level prediction is a later, separately "
    "validated stage."
)
