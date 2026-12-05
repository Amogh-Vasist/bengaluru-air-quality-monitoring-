# Phase-Shift V1 — first offline experiment

This is the first empirical stage, not a trained Phase-Shift model. It evaluates
station-local baselines before any spatial residual coupling is attempted.

## Why baselines first

A spatial model must beat simple forecasts at the same stations, pollutants,
horizons, and test timestamps. Otherwise its extra complexity is not justified.
The initial comparison is:

- **Persistence:** forecast the value observed exactly at the forecast issue time.
- **24-hour seasonal naive:** use the exact observation at the same hour on the previous day.
- Horizons: 1, 6, and 24 hours by default.

The final 20% of unique timestamps is held out chronologically. Each test
forecast is evaluated as a rolling-origin forecast using only reference
observations available at that forecast's issue time. For horizons above 24
hours the 24-hour seasonal reference would be in the future, so it is omitted.

## Data rules

- Source records come only from the eight CPCB workbooks in the repository.
- No imputation, interpolation, synthetic observations, or external weather.
- Duplicate station/pollutant/timestamp keys, negative values, invalid rows,
  and non-hour-aligned timestamps block the run or are rejected.
- Missing exact reference timestamps reduce evaluation coverage; they are not
  filled.
- Metrics are reported in source units. Do not interpret them as µg/m³ until
  the workbook units are confirmed.
- CPCB is the sole source. CPCB documentation distinguishes station concentration
  transmission (15-minute averages in its CAAQM protocol) from AQI calculation
  (running 24-hour windows for PM2.5/PM10 and other specified pollutant windows).
  AQI is a derived index, not the raw pollutant concentration series.
- The operator must confirm source timezone, workbook export interval, and whether
  each PM value is an hourly concentration or an already-running average. These
  are recorded in the experiment manifest; the runner does not infer them.
- Do not apply another 24-hour rolling mean to values already supplied as CPCB
  running averages. Baselines forecast the exact series present in the workbook;
  their interpretation depends on the verified value semantics.

## Run

After confirming the export metadata:

```bash
python scripts/run_phase_shift_baselines.py \\
  --source-timezone "Asia/Kolkata" \\
  --hourly-aggregation "REPLACE WITH THE DOCUMENTED CPCB EXPORT INTERVAL" \\
  --value-semantics "REPLACE WITH THE VERIFIED MEANING OF EACH PM VALUE"
```

The example timezone is illustrative only; use the timezone actually stated by
the CPCB export. Replace the aggregation text with the actual documented
method. Do not run with guessed values.

Outputs are written to artifacts/phase_shift_baselines/:
- baseline_metrics.csv
- data_quality.csv
- experiment_manifest.json

## Interpretation

Compare persistence and seasonal-naive results separately for each station,
pollutant, and horizon. Include the number of evaluated forecasts and coverage
alongside MAE/RMSE. Do not average away station-specific failures. A baseline
result is a benchmark, not evidence that Phase-Shift has learned spatial
transport. The next stage is to generate leakage-free rolling-origin baseline
residuals within training folds, then test whether the spatial correction adds
repeatable out-of-sample value.
