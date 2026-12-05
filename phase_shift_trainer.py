"""Offline, leakage-conscious Phase-Shift V1 evaluation for six CPCB stations.

This is not a live forecasting service. It requires an explicit, verified
CPCB export manifest and evaluates only the six stations with supplied
coordinate records. Wind-based delays are intentionally not used.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from phase_shift import (
    apply_residual_correction,
    build_lagged_residual_design,
    estimate_empirical_lag,
    fit_residual_couplings,
    regression_metrics,
)
from phase_shift_experiments import build_experiment_manifest
from phase_shift_network import SPATIAL_STATION_NAMES

REQUIRED_COLUMNS = {"station", "timestamp", "pollutant", "value"}


def _h_step_residuals(series: pd.Series, horizon: int) -> pd.Series:
    """Y(t)-Y(t-h), retaining only exact historical references."""
    series = series.sort_index().astype(float)
    prior = series.reindex(series.index - pd.Timedelta(hours=horizon))
    values = series.to_numpy(dtype=float) - prior.to_numpy(dtype=float)
    return pd.Series(values, index=series.index).dropna()


def _evaluate_phase_shift_single_fold(
    observations: pd.DataFrame,
    *,
    manifest: dict,
    horizons=(1, 6, 24),
    test_fraction=0.2,
    min_train_timestamps=72,
    max_lag_hours=6,
    min_lag_pairs=24,
    min_fit_rows=24,
    alpha=10.0,
    max_total_abs_weight=0.6,
    _split_index=None,
    _fold_id=1,
):
    """Fit empirical residual couplings on the first time block and test later.

    For each horizon, training residuals are Y(t)-Y(t-h). Pair lags and ridge
    couplings are estimated only inside the training block. For a horizon h,
    only source residual lags L >= h are eligible: shorter lags would require
    source data from after the forecast issue time. At each test origin, a
    source residual is used only when its timestamp is no later than the issue
    time. Missing references are skipped, never imputed. Metrics compare
    persistence and Phase-Shift on identical target timestamps.
    """
    missing = REQUIRED_COLUMNS.difference(observations.columns)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(sorted(missing)))
    if not 0 < test_fraction < 0.5:
        raise ValueError("test_fraction must be between 0 and 0.5.")
    if not horizons or any(int(h) != h or h <= 0 for h in horizons):
        raise ValueError("Horizons must be positive whole hours.")
    if max_lag_hours < 0 or min_lag_pairs < 3 or min_fit_rows < 3:
        raise ValueError("Invalid lag or fitting sample settings.")

    verified_manifest = build_experiment_manifest(
        source_timezone=manifest.get("source_timezone", ""),
        hourly_aggregation=manifest.get("hourly_aggregation", ""),
        value_semantics=manifest.get("value_semantics", ""),
        input_files=manifest.get("input_files", []),
    )
    frame = observations[list(REQUIRED_COLUMNS)].copy()
    frame["timestamp"] = pd.to_datetime(frame["timestamp"], errors="coerce")
    frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
    if frame.isna().any().any() or not np.isfinite(frame["value"]).all():
        raise ValueError("Null, invalid, or non-finite observations found.")
    if (frame["value"] < 0).any():
        raise ValueError("Negative pollutant values found.")
    if frame.duplicated(["station", "pollutant", "timestamp"]).any():
        raise ValueError("Duplicate station/pollutant/timestamp keys; resolve first.")
    if not (
        (frame["timestamp"].dt.minute == 0)
        & (frame["timestamp"].dt.second == 0)
        & (frame["timestamp"].dt.microsecond == 0)
    ).all():
        raise ValueError("Timestamps must be hour-aligned before model evaluation.")

    frame = frame[frame["station"].isin(SPATIAL_STATION_NAMES)].copy()
    if frame.empty:
        raise ValueError("No observations found for the six-station spatial network.")
    times = pd.DatetimeIndex(sorted(frame["timestamp"].unique()))
    if len(times) < min_train_timestamps + 2:
        raise ValueError("Insufficient timestamps for chronological model evaluation.")
    split_at = (
        int(_split_index) if _split_index is not None
        else int(np.floor(len(times) * (1.0 - test_fraction)))
    )
    if split_at < min_train_timestamps or split_at >= len(times):
        raise ValueError("Chronological split leaves too few training/test timestamps.")
    train_end = times[split_at - 1]
    test_start = times[split_at]
    train_grid = pd.date_range(times[0], train_end, freq="h")

    metric_rows = []
    fitted_models = {}

    for pollutant in sorted(frame["pollutant"].unique()):
        pollutant_frame = frame[frame["pollutant"] == pollutant]
        series_by_station = {
            station: group.sort_values("timestamp").set_index("timestamp")["value"].astype(float)
            for station, group in pollutant_frame.groupby("station")
        }
        for horizon in horizons:
            residual_by_station = {
                station: _h_step_residuals(series, int(horizon))
                for station, series in series_by_station.items()
            }
            training_rows = []
            for station, residual_series in residual_by_station.items():
                training_rows.extend(
                    {
                        "timestamp": timestamp,
                        "station": station,
                        "residual": float(value),
                    }
                    for timestamp, value in residual_series.loc[
                        residual_series.index <= train_end
                    ].items()
                )
            training_residuals = pd.DataFrame(
                training_rows, columns=["timestamp", "station", "residual"]
            )

            for target in sorted(series_by_station):
                target_residual = residual_by_station[target].reindex(train_grid)
                source_lags = {}
                lag_details = {}
                for source in sorted(series_by_station):
                    if source == target:
                        continue
                    source_residual = residual_by_station[source].reindex(train_grid)
                    lag_result = estimate_empirical_lag(
                        source_residual.to_numpy(dtype=float),
                        target_residual.to_numpy(dtype=float),
                        max_lag_hours=max_lag_hours,
                        min_pairs=min_lag_pairs,
                    )
                    # At horizon h, only L >= h is observable at issue time t-h.
                    # Exclude unavailable short/zero lags before fitting.
                    if lag_result is not None and lag_result.lag_hours >= int(horizon):
                        source_lags[source] = lag_result.lag_hours
                        lag_details[source] = {
                            "lag_hours": lag_result.lag_hours,
                            "method": lag_result.method,
                            "confidence": lag_result.confidence,
                        }

                weights = {}
                design_rows = 0
                if source_lags and not training_residuals.empty:
                    X, y = build_lagged_residual_design(
                        training_residuals, target, source_lags
                    )
                    design_rows = len(X)
                    if design_rows >= min_fit_rows:
                        weights = fit_residual_couplings(
                            X, y, alpha=alpha,
                            max_total_abs_weight=max_total_abs_weight,
                        )

                model_key = f"fold_{_fold_id}|{target}|{pollutant}|{int(horizon)}h"
                fitted_models[model_key] = {
                    "target_station": target,
                    "pollutant": pollutant,
                    "horizon_hours": int(horizon),
                    "training_end": train_end.isoformat(),
                    "source_lags": lag_details,
                    "couplings": weights,
                    "training_design_rows": design_rows,
                    "status": "fitted" if weights else "baseline_only_no_supported_couplings",
                }

                target_series = series_by_station[target]
                actuals, baseline_predictions, phase_predictions = [], [], []
                seasonal_actuals, seasonal_predictions = [], []
                terms_used = []
                test_target = target_series.loc[target_series.index >= test_start]
                for target_time, actual in test_target.items():
                    issue_time = target_time - pd.Timedelta(hours=int(horizon))
                    if issue_time > train_end and issue_time not in target_series.index:
                        continue
                    if issue_time not in target_series.index:
                        continue
                    baseline = float(target_series.loc[issue_time])
                    seasonal_time = target_time - pd.Timedelta(hours=24)
                    if int(horizon) <= 24 and seasonal_time <= issue_time and seasonal_time in target_series.index:
                        seasonal_actuals.append(float(actual))
                        seasonal_predictions.append(float(target_series.loc[seasonal_time]))
                    lagged_source_residuals = {}
                    used = 0
                    for feature_name in weights:
                        source, lag_text = feature_name.rsplit("__lag_", 1)
                        lag = int(lag_text.removesuffix("h"))
                        source_time = target_time - pd.Timedelta(hours=lag)
                        # A source residual must be observable at issue time.
                        if source_time > issue_time or source not in residual_by_station:
                            continue
                        source_residual = residual_by_station[source]
                        if source_time not in source_residual.index:
                            continue
                        lagged_source_residuals[feature_name] = float(
                            source_residual.loc[source_time]
                        )
                        used += 1
                    prediction = apply_residual_correction(
                        baseline, lagged_source_residuals, weights
                    )
                    actuals.append(float(actual))
                    baseline_predictions.append(baseline)
                    phase_predictions.append(prediction)
                    terms_used.append(used)

                if not actuals:
                    continue
                baseline_metrics = regression_metrics(actuals, baseline_predictions)
                phase_metrics = regression_metrics(actuals, phase_predictions)
                common = {
                    "Fold": int(_fold_id),
                    "Station": target,
                    "Pollutant": pollutant,
                    "Horizon (hours)": int(horizon),
                    "Train end": train_end.isoformat(),
                    "Test start": test_start.isoformat(),
                    "Test targets": len(test_target),
                    "Evaluated forecasts": len(actuals),
                    "Evaluation coverage (%)": round(
                        100 * len(actuals) / max(1, len(test_target)), 1
                    ),
                    "Mean spatial terms used": round(float(np.mean(terms_used)), 2),
                    "Training design rows": design_rows,
                }
                metric_rows.append({
                    **common, "Model": "persistence",
                    "MAE (source units)": baseline_metrics["mae"],
                    "RMSE (source units)": baseline_metrics["rmse"],
                })
                metric_rows.append({
                    **common, "Model": "phase_shift_empirical",
                    "MAE (source units)": phase_metrics["mae"],
                    "RMSE (source units)": phase_metrics["rmse"],
                })
                if seasonal_actuals:
                    seasonal_metrics = regression_metrics(seasonal_actuals, seasonal_predictions)
                    metric_rows.append({
                        **{**common,
                           "Evaluated forecasts": len(seasonal_actuals),
                           "Evaluation coverage (%)": round(
                               100 * len(seasonal_actuals) / max(1, len(test_target)), 1
                           ),
                           "Mean spatial terms used": 0.0},
                        "Model": "seasonal_naive_24h",
                        "MAE (source units)": seasonal_metrics["mae"],
                        "RMSE (source units)": seasonal_metrics["rmse"],
                    })

    return {
        "manifest": verified_manifest,
        "metrics": pd.DataFrame(metric_rows),
        "models": fitted_models,
        "training_end": train_end,
        "test_start": test_start,
        "status": "offline_evaluation_only_not_a_live_forecaster",
        "fold_id": int(_fold_id),
    }



def evaluate_phase_shift_v1(
    observations: pd.DataFrame,
    *,
    manifest: dict,
    horizons=(1, 6, 24),
    test_fraction=0.2,
    fold_count=3,
    min_train_timestamps=72,
    max_lag_hours=6,
    min_lag_pairs=24,
    min_fit_rows=24,
    alpha=10.0,
    max_total_abs_weight=0.6,
):
    """Evaluate disjoint test windows with expanding training history.

    The final test_fraction of unique timestamps is reserved for evaluation
    and partitioned into fold_count consecutive, non-overlapping windows.
    Each fold trains only on timestamps before its test window; later folds
    receive a larger training history. All lag selection and coupling fits are
    repeated independently inside each fold. Metrics include a fold identifier.
    """
    if not isinstance(fold_count, int) or fold_count < 2:
        raise ValueError("fold_count must be an integer of at least 2.")
    if not 0 < test_fraction < 0.5:
        raise ValueError("test_fraction must be between 0 and 0.5.")
    missing = REQUIRED_COLUMNS.difference(observations.columns)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(sorted(missing)))
    timestamps = pd.to_datetime(observations["timestamp"], errors="coerce")
    if timestamps.isna().any():
        raise ValueError("Null or invalid timestamps found.")
    times = pd.DatetimeIndex(sorted(timestamps.unique()))
    if len(times) < min_train_timestamps + 2 * fold_count:
        raise ValueError(
            "Insufficient timestamps for the requested expanding-window folds."
        )
    first_test = int(np.floor(len(times) * (1.0 - test_fraction)))
    if first_test < min_train_timestamps:
        raise ValueError("Initial training window is shorter than min_train_timestamps.")
    boundaries = np.linspace(first_test, len(times), fold_count + 1, dtype=int)
    if np.any(np.diff(boundaries) < 2):
        raise ValueError("Each evaluation fold must contain at least two timestamps.")

    all_metrics = []
    all_models = {}
    fold_summaries = []
    for fold_index in range(fold_count):
        split_index = int(boundaries[fold_index])
        end_exclusive = int(boundaries[fold_index + 1])
        fold_end = times[end_exclusive - 1]
        prefix = observations.loc[timestamps <= fold_end].copy()
        result = _evaluate_phase_shift_single_fold(
            prefix,
            manifest=manifest,
            horizons=horizons,
            test_fraction=test_fraction,
            min_train_timestamps=min_train_timestamps,
            max_lag_hours=max_lag_hours,
            min_lag_pairs=min_lag_pairs,
            min_fit_rows=min_fit_rows,
            alpha=alpha,
            max_total_abs_weight=max_total_abs_weight,
            _split_index=split_index,
            _fold_id=fold_index + 1,
        )
        if not result["metrics"].empty:
            all_metrics.append(result["metrics"])
        all_models.update(result["models"])
        fold_summaries.append({
            "fold": fold_index + 1,
            "training_end": result["training_end"].isoformat(),
            "test_start": result["test_start"].isoformat(),
            "test_end": fold_end.isoformat(),
            "training_timestamps": split_index,
            "test_timestamps": end_exclusive - split_index,
        })

    metrics = (
        pd.concat(all_metrics, ignore_index=True)
        if all_metrics else pd.DataFrame()
    )
    if metrics.empty:
        raise ValueError("No eligible forecasts were evaluated in any fold.")
    verified_manifest = dict(result["manifest"])
    verified_manifest["evaluation"] = (
        f"expanding-window rolling-origin; {fold_count} disjoint folds "
        f"within final {test_fraction:.0%} chronological holdout"
    )
    return {
        "manifest": verified_manifest,
        "metrics": metrics,
        "models": all_models,
        "training_end": pd.Timestamp(fold_summaries[-1]["training_end"]),
        "test_start": pd.Timestamp(fold_summaries[0]["test_start"]),
        "folds": fold_summaries,
        "status": "offline_evaluation_only_not_a_live_forecaster",
    }
