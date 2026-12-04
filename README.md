# Bengaluru Air-Aware Traffic Control

A Streamlit research prototype for visualising regional particulate estimates,
weather conditions, Bengaluru reference locations, and illustrative traffic
mitigation scenarios.

## Run locally

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
streamlit run app.py
```

## Streamlit Community Cloud

1. Select this repository and the branch you want to deploy.
2. Set the app entry point to `app.py`.
3. Keep `requirements.txt` in the repository root.
4. Optional: add `DATA_GOV_API_KEY` in the app's Secrets settings to enable
   the government-feed request.

The app can display the regional Open-Meteo baseline without the optional
government API key. If the regional API is unavailable, the dashboard reports
the failure rather than inventing pollution observations.

## Model and data limitations

- Open-Meteo PM2.5 and PM10 values are regional, model-derived estimates, not
  direct readings at each listed corridor or reference station.
- The current training pipeline synthesises station-level targets from the
  regional baseline and hand-authored station metadata. It does **not** train
  on measured CPCB/KSPCB station time series.
- Consequently, its validation results measure agreement with that synthetic
  simulation, not real-world air-quality forecasting accuracy.
- The live dashboard only has a single current government-feed residual per
  matched station. It does not have the historical station residual sequence
  needed for genuine wind-transport lag estimation; lagged lookups therefore
  fall back to the current observation.
- PM-only AQI is an indicative particulate sub-index, not a complete official
  CPCB AQI. The traffic-control reduction factors are illustrative scenarios,
  not measured intervention effects.

Do not use this prototype as an official pollution-monitoring source or as an
autonomous traffic-control system. To claim predictive accuracy, replace the
synthetic training targets with timestamped, quality-controlled station
measurements and evaluate on a strictly later time period that was never used
for fitting or feature selection.

## Basic tests

```bash
python -m unittest discover -s tests -v
```
