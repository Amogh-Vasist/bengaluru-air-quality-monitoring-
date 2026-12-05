"""Leakage-conscious offline baselines for CPCB hourly station observations.
This module evaluates station-local baselines only; it does not fit Phase-Shift,
impute missing values, or produce live forecasts.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from phase_shift import regression_metrics

REQUIRED_COLUMNS = {"station", "timestamp", "pollutant", "value"}


def evaluate_naive_baselines(observations, *, horizons=(1, 6, 24),
                             test_fraction=0.2, min_train_timestamps=48):
    """Evaluate rolling-origin persistence and 24-hour seasonal-naive baselines.

    The final time block is held out globally. Missing reference timestamps are
    skipped, never filled. Seasonal-naive is omitted for horizons above 24h to
    avoid using observations later than the forecast issue time.
    """
    missing = REQUIRED_COLUMNS.difference(observations.columns)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(sorted(missing)))
    if not 0 < test_fraction < 0.5:
        raise ValueError("test_fraction must be between 0 and 0.5.")
    if not horizons or any(int(h) != h or h <= 0 for h in horizons):
        raise ValueError("Horizons must be positive whole hours.")
    frame = observations[list(REQUIRED_COLUMNS)].copy()
    frame["timestamp"] = pd.to_datetime(frame["timestamp"], errors="coerce")
    frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
    if frame.isna().any().any() or not np.isfinite(frame["value"]).all():
        raise ValueError("Null, invalid, or non-finite observations found.")
    if (frame["value"] < 0).any():
        raise ValueError("Negative pollutant values found.")
    if frame.duplicated(["station", "pollutant", "timestamp"]).any():
        raise ValueError("Duplicate station/pollutant/timestamp rows; resolve first.")
    times = pd.DatetimeIndex(sorted(frame["timestamp"].unique()))
    if len(times) < max(10, min_train_timestamps + 2):
        raise ValueError("Insufficient unique timestamps for evaluation.")
    split_at = int(np.floor(len(times) * (1 - test_fraction)))
    if split_at < min_train_timestamps or split_at >= len(times):
        raise ValueError("Chronological split leaves too few training/test timestamps.")
    test_start, test_end = times[split_at], times[-1]
    rows = []
    for (station, pollutant), group in frame.groupby(["station", "pollutant"]):
        series = group.sort_values("timestamp").set_index("timestamp")["value"].astype(float)
        train_count = int((series.index < test_start).sum())
        test_actual = series.loc[(series.index >= test_start) & (series.index <= test_end)]
        if train_count < min_train_timestamps or test_actual.empty:
            continue
        for horizon in horizons:
            persistence_actual, persistence_pred = [], []
            seasonal_actual, seasonal_pred = [], []
            for target_time, actual in test_actual.items():
                issue_time = target_time - pd.Timedelta(hours=int(horizon))
                if issue_time in series.index:
                    persistence_actual.append(float(actual))
                    persistence_pred.append(float(series.loc[issue_time]))
                seasonal_time = target_time - pd.Timedelta(hours=24)
                if horizon <= 24 and seasonal_time <= issue_time and seasonal_time in series.index:
                    seasonal_actual.append(float(actual))
                    seasonal_pred.append(float(series.loc[seasonal_time]))
            total = len(test_actual)
            candidates = [("persistence", persistence_actual, persistence_pred)]
            if horizon <= 24:
                candidates.append(("seasonal_naive_24h", seasonal_actual, seasonal_pred))
            for name, actuals, predictions in candidates:
                metrics = regression_metrics(actuals, predictions) if actuals else {"n": 0, "mae": None, "rmse": None}
                n = metrics["n"]
                rows.append({
                    "Station": station, "Pollutant": pollutant,
                    "Horizon (hours)": int(horizon), "Baseline": name,
                    "Train observations": train_count, "Test targets": total,
                    "Evaluated forecasts": n,
                    "Evaluation coverage (%)": round(100 * n / total, 1),
                    "MAE (source units)": metrics["mae"],
                    "RMSE (source units)": metrics["rmse"],
                    "Test start": test_start.isoformat(), "Test end": test_end.isoformat(),
                    "Status": "Evaluated" if n else "No exact historical references",
                })
    return pd.DataFrame(rows)


def build_experiment_manifest(*, source_timezone, hourly_aggregation, value_semantics, input_files):
    """Record explicit CPCB export semantics and provenance for reproducibility."""
    timezone = str(source_timezone).strip()
    aggregation = str(hourly_aggregation).strip()
    semantics = str(value_semantics).strip()
    if not timezone:
        raise ValueError("Confirm the source timezone before experiments.")
    if not aggregation or aggregation.lower() in {"unknown", "not known", "unverified"}:
        raise ValueError("Confirm the documented export interval/aggregation method.")
    if not semantics or semantics.lower() in {"unknown", "not known", "unverified"}:
        raise ValueError("Confirm whether workbook values are hourly concentrations or rolling averages.")
    if not input_files:
        raise ValueError("List the source workbooks used.")
    return {
        "source": "CPCB only",
        "source_timezone": timezone,
        "hourly_aggregation": aggregation,
        "value_semantics": semantics,
        "aqi_methodology": "CPCB running-average windows; AQI is derived separately from pollutant concentrations",
        "input_files": sorted(str(name) for name in input_files),
        "imputation": "none",
        "evaluation": "chronological rolling-origin; final time block held out",
    }
