# Bengaluru Air Quality Monitor

A Streamlit dashboard for inspecting measured particulate observations supplied
in CPCB Excel workbooks, with an optional OpenStreetMap road-selection map.
The application does **not** generate forecasts yet.

## Current measured-data scope

The repository currently includes eight station workbooks:

- Bapuji Nagar
- BTM Layout
- Hebbal
- Hombegowda Nagar
- Jayanagar
- Jigani
- Peenya
- Silk Board

The six other stations from the wider project scope do not currently have
usable workbooks in this repository. They remain unavailable; no readings are
estimated, copied from nearby stations, or synthetically generated. BTM Layout
is retained in the station list.

The dashboard parses timestamped PM2.5 and PM10 values from recognised workbook
headers. It displays workbook parsing status, station summaries, measured
history, downloadable parsed observations, and raw workbook previews.

## Data integrity and readiness

- The supplied CPCB workbooks are the only air-quality measurement source.
- OpenStreetMap supplies map tiles and road identity only; it is not an
  air-quality source.
- Missing observations are never imputed.
- The pre-AI audit reports hourly gaps within each pollutant's observed date
  range, duplicate and conflicting timestamps, non-hour-aligned timestamps,
  negative values and unusually high values for review.
- Duplicate timestamp/pollutant rows are collapsed to the last row for the
  dashboard view, but duplicate and conflicting-group counts are reported in
  the workbook audit. Resolve conflicts against the original CPCB workbook
  before training.
- Timestamps are parsed as supplied and are not timezone-converted. Confirm
  the workbook timezone and measurement units from the source export before
  creating a training dataset.
- The PM-only indicative AQI shown by the dashboard is not the complete
  official CPCB AQI; it uses only PM2.5 and PM10 and is labelled accordingly.
- Official station IDs and operating agencies for the eight workbook stations
  are reconciled against the CPCB reply filed before the National Green
  Tribunal in OA 1069/2024, Annexure-I (20 January 2025):
  [CPCB station list in the NGT filing](https://www.greentribunal.gov.in/sites/default/files/news_updates/REPLY%20BY%20R-1%20CPCB%20IN%20OA%20NO.%201069%20of%202024%20News%20Item%20titled%20CSE%20report%20finds%20dangerous%20increase%20in%20ozone%20pollution%20across%20urban%20India.pdf).
- Official coordinates and current operational status remain unverified and
  are deliberately left blank. No coordinates are guessed. Coordinate
  verification is still required before spatial modelling.

## AI / forecasting status

The original `PhaseShiftCouplingModel` code is preserved in
`spatial_features.py`, but it is not currently connected to the dashboard or
trained as a concentration forecaster. Its default coefficients and legacy
station metadata are not validated model parameters. It must not be presented
as a trained or evaluated AI model.

The previous synthetic-data training route remains disabled. The legacy
Phase-Shift feature set also contains manually assigned terrain, dust and
commuting descriptors; these are not measurements from the CPCB workbooks and
must be independently sourced, justified or removed before training. No model
should be trained until the following are completed:

1. Inspect the actual workbook layouts and confirm parsed values against the
   original CPCB exports.
2. Resolve duplicate conflicts, timestamp timezone, units, cadence and missing
   intervals; preserve missingness rather than filling it.
3. Verify official coordinates and current operational status for each
   workbook station; official station IDs and operating agencies are now
   recorded from the CPCB filing cited above.
4. Confirm which genuine meteorological variables are available and authorised.
   Wind-dependent transport features remain disabled without a defensible
   wind source.
5. Build chronological train/validation/test splits and compare persistence
   and conventional time-series baselines against the Phase-Shift approach.
6. Report MAE/RMSE by station, pollutant and forecast horizon before exposing
   any forecast in the app.
7. Define and validate a scientifically defensible method for translating
   station forecasts to road locations. A nearby station reading must not be
   relabelled as a road-level measurement.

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

Deploy the repository using `.streamlit/app.py` as the entry point. That
launcher forwards execution to the root `app.py` and refreshes cached imports
for the workbook and road modules. No data.gov.in API key is required by the
current workbook-based dashboard.

## Tests

```bash
python -m unittest discover -s tests -v
```
