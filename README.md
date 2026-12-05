# Bengaluru Air Quality Monitor

A Streamlit dashboard for inspecting measured particulate observations supplied
in CPCB Excel workbooks, with an optional OpenStreetMap road-selection map and a
separate **Phase-Shift AI** page showing model architecture, implementation
status, data gates and validation requirements. The application does **not**
publish forecasts.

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

The dashboard recognises all eight CPCB AQI pollutant headers (PM2.5, PM10,
NO2, SO2, CO, O3, NH3 and Pb) and parses only pollutants actually present in
the CPCB workbooks. The completeness audit reports each pollutant separately;
missing gas/metal observations remain missing and are never fabricated. The
app displays workbook parsing status, station summaries, measured history,
downloadable parsed observations, and raw workbook previews. Use the
Streamlit multipage navigation to open **Phase-Shift AI** for a visual summary
of the model and its current readiness. That page is a status/methodology view,
not a live prediction interface.

## CPCB live station feed

The Streamlit app has a separate, manually refreshed CPCB live-data panel.
It queries the public CPCB dashboard's station-parameter endpoint for the
eight configured Bengaluru station IDs and shows per-station success/failure,
the metric values returned by CPCB, CPCB's reported update time, and recent
chart points when available.

The dashboard endpoint is browser-facing and is not a versioned public API
contract. The connector validates its response shape and fails per station
rather than substituting another source. The live panel is deliberately
separate from the historical workbook data. CPCB dashboard metrics may be
aggregated/provisional; they are not assumed to be raw 15-minute observation

An optional private Supabase archive and hourly GitHub Actions collector are
documented in [the CPCB live cloud archive setup](docs/cpcb_live_cloud_archive.md).
The collector stores source-faithful metric snapshots and raw chart timestamps;
it does not publish the readings to GitHub or make them Phase-Shift training
data automatically. Source timezone, cadence, units and averaging semantics
must still be verified before those observations can enter model evaluation.
s
and are not yet used for AQI recomputation, rolling-window preparation, or
model training. See [the live-feed integration notes](docs/cpcb_live_station_feed.md).

## Data integrity and station geometry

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
  the workbook timezone, measurement units and export aggregation from the
  source export before creating a training dataset.
- The currently displayed indicative index remains PM-only; it is not the
  complete official CPCB AQI. Parsing and completeness auditing all eight
  pollutants does not imply that all eight are present in the workbooks.
- A standalone CPCB AQI calculation core now implements all eight pollutant
  breakpoints and official data-eligibility rules. It is not yet connected to
  workbook rows or the dashboard because export averaging semantics remain
  unverified; the PM-only indicator remains labelled indicative.
- Official station IDs and operating agencies for the eight workbook stations
  are reconciled against the CPCB reply filed before the National Green
  Tribunal in OA 1069/2024, Annexure-I (20 January 2025):
  [CPCB station list in the NGT filing](https://www.greentribunal.gov.in/sites/default/files/news_updates/REPLY%20BY%20R-1%20CPCB%20IN%20OA%20NO.%201069%20of%202024%20News%20Item%20titled%20CSE%20report%20finds%20dangerous%20increase%20in%20ozone%20pollution%20across%20urban%20India.pdf).
- Six station coordinates supplied by the project owner are recorded with
  provenance from the Government of India OGD visualization:
  [OGD station visualization](https://visualize.data.gov.in/?inst=3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69).
  These coordinate records are not claimed to originate from the CPCB NGT
  station-ID annexure. Their station identity/current operational status
  should be cross-checked before physical wind-transport modelling.
- The six-node spatial graph currently includes Bapuji Nagar, BTM Layout,
  Hebbal, Jayanagar 5th Block, Jigani and Silk Board. Peenya is excluded
  because the supplied OGD candidate was listed as Shivapura_Peenya/KSPCB,
  which does not yet reconcile with the workbook's Peenya/CPCB station record.
  Hombegowda Nagar is excluded because no coordinate was present in the
  supplied OGD station table.

## CPCB AQI window preparation

A separate guarded window builder now prepares hourly pollutant windows for
the CPCB AQI calculator. It requires an explicitly reviewed source-semantics
record and refuses unverified timezones, interval labels, cadence, units, or
pre-averaged/running-average values. It also rejects duplicate hourly records
and does not impute missing observations.

This utility is not connected to the workbooks or dashboard: the supplied
export semantics remain unverified. Its CO/O3 implementation conservatively
requires a complete trailing eight-hour window. See
[the window-builder contract](docs/cpcb_aqi_window_builder.md).

## AI / forecasting status

The original `PhaseShiftCouplingModel` in `spatial_features.py` is legacy
research code and is not used as a trained forecaster. Its hand-assigned
terrain, dust and commuting features and default coefficients are not
validated CPCB measurements or learned model parameters.

The repository now contains:
- `phase_shift_network.py`: a six-station directed geometry graph with
  great-circle distance and source-to-target bearing, using attributed
  coordinate records.
- `phase_shift_trainer.py`: an offline Phase-Shift V1 evaluation pipeline.
  It estimates empirical residual lags and ridge couplings on the training
  time block only, then compares persistence with spatial residual correction
  across three disjoint expanding-window chronological test folds by default. It only uses source residuals available
  by each forecast issue time.
- `phase_shift.py`: shared lag, coupling, baseline and metric primitives.

The new pipeline has **not** been run on the CPCB workbooks and does not
publish live or road-level forecasts. It requires a reviewed CPCB metadata
JSON record with source-document evidence for timezone, timestamp interval
convention, export aggregation, and pollutant-specific units and value semantics for all
eight CPCB AQI pollutants. The runner rejects incomplete or unreviewed metadata, duplicate keys, negative
values and non-hour-aligned timestamps. No second rolling average is applied
automatically.

Wind-based physical delays remain disabled until verified wind observations
with approved provenance, units and timestamps are available. The initial
Phase-Shift implementation uses empirical training-fold lags only; those are
predictive associations, not proof of atmospheric transport or causality.
The synthetic values in unit tests are test fixtures only and are never
project training data.

Before publishing forecasts:
1. Inspect the actual workbook layouts and confirm parsed values against the
   original CPCB exports.
2. Resolve duplicate conflicts, timezone, units, export cadence and value
   semantics; preserve missingness rather than filling it.
3. Cross-check the six supplied coordinate records against station identities;
   resolve Peenya and Hombegowda metadata separately.
4. Run the offline evaluation on verified CPCB data and report MAE/RMSE,
   coverage and sample counts by station, pollutant and horizon.
5. Require repeatable improvement over local baselines before enabling
   forecasts in the app.
6. Define and independently validate a method for translating station
   forecasts to road locations. A nearby station reading must not be relabelled
   as a road-level measurement.

## Run the Phase-Shift offline evaluation

The Phase-Shift V1 command-line runner is implemented, but it is gated on
verified CPCB export metadata. Do not guess the required timezone, hourly
aggregation procedure or pollutant value semantics.

Once those facts are confirmed from CPCB documentation, see
[`docs/phase_shift_training.md`](docs/phase_shift_training.md) for the
command and output artifacts. The runner blocks on unresolved source-data
quality issues and writes offline evaluation metrics/diagnostics only; it
does not enable live predictions in Streamlit.

## Run locally

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
streamlit run app.py
```

## Tests

```bash
python -m unittest discover -s tests -v
```
