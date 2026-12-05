# Six-station Phase-Shift V1 implementation

## Scope

The initial spatial graph contains six stations: Bapuji Nagar, BTM Layout,
Hebbal, Jayanagar 5th Block (workbook key `Jayanagar`), Jigani and Silk Board.
Coordinates are recorded in `station_metadata.py` with the Government of
India OGD visualization as their provenance. This does not assert that the
coordinate values came from the CPCB station-ID filing. Cross-check station
identity and current operation before using physical wind transport.

Peenya is intentionally excluded because the supplied OGD table's
`Shivapura_Peenya` entry was labelled KSPCB, while the workbook's Peenya
record is mapped to CPCB `site_163`. Hombegowda Nagar is excluded because
the supplied table did not contain it. Their workbook observations remain
available for station-local analysis.

## Spatial graph

`phase_shift_network.build_six_station_network()` returns six nodes and all
30 directed source-to-target pairs. Each pair contains great-circle distance
(km) and bearing (degrees clockwise from north). It does not assign wind,
traffic, terrain or emission attributes.

## CPCB workbook forensic audit

The Streamlit dashboard includes a read-only workbook structure audit. It
reports workbook properties, sheet visibility, recognised CPCB AQI pollutant header labels,
unit text found near headers, formula-cell counts, and the most common spacing
between timestamps already parsed by the CPCB workbook reader.

These are observations about the supplied files, not proof of the instrument
sampling interval or the averaging window represented by PM values. Excel
date/time serials are timezone-naive; a timestamp displayed in a workbook does
not establish whether it represents IST unless the CPCB export documentation
says so. The audit therefore labels timestamps "as supplied" and deliberately
reports pollutant value semantics as not inferable from workbook structure
alone. CPCB export documentation remains necessary before training.

## Initial Phase-Shift evaluator

Call `evaluate_phase_shift_v1(observations, manifest=...)` from
`phase_shift_trainer.py` with long-form columns:

- `station`
- `timestamp`
- `pollutant`
- `value`

The manifest must explicitly provide:
- `source_timezone`
- `hourly_aggregation`
- `value_semantics`
- `input_files`

The manifest is a required operator assertion, not something inferred from
Excel cell formatting. Do not fill it with guesses. In particular, confirm
whether each pollutant's values are hourly concentrations or CPCB running averages, and
whether the source timestamps are local time or another timezone.

For each pollutant and horizon, the evaluator:
1. Sorts observations by timestamp and reserves the final 20% of unique
   timestamps for evaluation, partitioned into three disjoint test windows.
   Training history expands before each successive window.
2. Creates exact-reference residuals (R_h(t)=Y(t)-Y(t-h)); missing
   references are left missing.
3. Estimates non-negative empirical source-to-target lags using training
   residuals only.
4. For horizon h, retains only source residual lags L >= h, because shorter
   lags would require a source observation after the forecast issue time.
5. Fits ridge residual couplings on the training block with a fixed L1
   influence cap.
6. Evaluates persistence, 24-hour seasonal-naive (when temporally available),
   and Phase-Shift residual correction separately in each test window.
   Persistence and Phase-Shift use identical target timestamps within a fold.
7. Rechecks at inference that every source residual timestamp is no later
   than the forecast issue time. It never reads future source observations.

The evaluator reports source-unit MAE/RMSE, evaluated sample count, coverage,
training design size and mean number of spatial terms used, with a fold ID and
training/test dates. Phase-Shift MAE/RMSE skill versus persistence is reported
only on the identical target timestamps used by both methods. Seasonal-naive
coverage can differ, so no paired skill score is assigned to it.

A cross-fold summary is also produced per station, pollutant, horizon and
model. MAE is weighted by evaluated sample count; pooled RMSE is reconstructed
from weighted fold mean-squared errors rather than averaging fold RMSEs.
Coverage is total evaluated forecasts divided by total fold target
opportunities. The summary includes fold count, sample count and paired
Phase-Shift skill versus persistence. Positive skill indicates lower error
than persistence; negative skill indicates worse performance. Fold-level
results remain available so aggregation cannot conceal instability. It does not tune hyperparameters on the test
block, calculate AQI, train on road labels, or create a live prediction API.

## Reproducible command-line evaluation

After verifying the exact CPCB export documentation, copy
`config/cpcb_export_metadata.example.json` to
`config/cpcb_export_metadata.json`. Complete every required field, attach
page/section evidence for timezone, timestamp interval convention, aggregation,
and each pollutant included in the experiment, then set review status to `verified` only after an
actual evidence review. The runner validates this record and rejects missing,
placeholder, invalid-timezone, or unreviewed metadata.

Run:

```bash
python scripts/run_phase_shift_v1.py --metadata-file config/cpcb_export_metadata.json --horizons 1,6,24
```

The template intentionally contains null fields and is not a valid experiment
record. Do not fill fields from assumptions or copy generic CPCB AQI windows
as evidence of workbook value semantics. The runner records the evidence
references and reviewed metadata in the output experiment manifest.

The runner rechecks workbook diagnostics and blocks on missing spatial-network
stations, conflicting duplicate groups, invalid/non-numeric/negative source
rows, non-hour-aligned timestamps and values above 1000 source units requiring
manual review. This is a unit-agnostic screening heuristic, not a CPCB
pollutant threshold or a claim that the workbook values are in µg/m³.
It writes four artifacts under `artifacts/phase_shift_v1/`:
`phase_shift_metrics.csv`, `data_quality.csv`,
`model_diagnostics.json` and `experiment_manifest.json`. These are
offline held-out evaluation results and model diagnostics, not a live forecast
or a deployable prediction service.

## Current limitations and safeguards

- The evaluator is an offline research experiment, not a production forecaster.
- It requires verified CPCB export semantics/timezone/aggregation before run.
- It rejects duplicate station/pollutant/timestamp keys, negative values,
  invalid values and timestamps not aligned to the hour.
- Gaps are not imputed. Exact missing baseline/source references are skipped.
- Empirical lag is predictive association, not causal proof of pollution
  transport.
- No wind data is assumed or fetched. Physical advection lag is a later
  extension after wind provenance and station geometry are verified.
- Coordinates alone do not establish atmospheric transport.
- A single held-out time block is preliminary evidence only. Repeatable
  rolling-origin evaluation and uncertainty calibration are required before
  any dashboard forecast is enabled.
- No road-level estimate is produced.

## Test suite

Run:

```bash
python -m unittest discover -s tests -v
```

Synthetic time series in unit tests exercise code paths only. They are not
CPCB observations and must never be used as project training data.
