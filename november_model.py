"""Pooled CPCB-only November 2026 next-observation model experiment.

This is a diagnostic ML experiment, not a fixed-hour air-quality forecast.
It uses the supplied CPCB workbooks only, never fills missing observations,
and splits by timestamp so later records cannot enter the training fold.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from cpcb_excel_data import EXPECTED_STATION_FILES, POLLUTANT_ALIASES

NOVEMBER_START = pd.Timestamp("2026-11-01 00:00:00")
DECEMBER_START = pd.Timestamp("2026-12-01 00:00:00")
MIN_SAMPLES = 60
LAGS = (1, 2, 3)


def _metrics(actual, predicted):
    actual = np.asarray(actual, dtype=float)
    predicted = np.asarray(predicted, dtype=float)
    errors = actual - predicted
    mae = float(np.mean(np.abs(errors)))
    rmse = float(np.sqrt(np.mean(errors ** 2)))
    denominator = float(np.sum((actual - np.mean(actual)) ** 2))
    r2 = (
        float(1.0 - np.sum(errors ** 2) / denominator)
        if denominator > 0 else None
    )
    return mae, rmse, r2


def _features(frame):
    numeric = frame[["lag_1", "lag_2", "lag_3", "gap_hours"]].astype(float).copy()
    for station in EXPECTED_STATION_FILES:
        numeric[f"station__{station}"] = (frame["station"] == station).astype(float)
    return numeric


def _build_samples(observations, workbook_audit):
    required = {"station", "timestamp", "pollutant", "value"}
    if not required.issubset(observations.columns):
        raise ValueError(f"observations must contain {sorted(required)}")

    data = observations[list(required)].copy()
    data["timestamp"] = pd.to_datetime(data["timestamp"], errors="coerce")
    data["value"] = pd.to_numeric(data["value"], errors="coerce")
    data = data.dropna(subset=["station", "timestamp", "pollutant", "value"])
    data = data[
        (data["timestamp"] >= NOVEMBER_START)
        & (data["timestamp"] < DECEMBER_START)
        & (data["value"] >= 0)
        & data["station"].isin(EXPECTED_STATION_FILES)
        & data["pollutant"].isin(POLLUTANT_ALIASES)
    ]

    conflicts = set()
    if workbook_audit is not None and not workbook_audit.empty:
        for _, row in workbook_audit.iterrows():
            station = row.get("Station")
            for pollutant in POLLUTANT_ALIASES:
                count = pd.to_numeric(
                    row.get(f"{pollutant} conflicting duplicate groups", 0),
                    errors="coerce",
                )
                if pd.notna(count) and count > 0:
                    conflicts.add((station, pollutant))

    rows = []
    excluded = set()
    for (station, pollutant), group in data.groupby(
        ["station", "pollutant"], sort=True
    ):
        if (station, pollutant) in conflicts:
            excluded.add((station, pollutant))
            continue
        group = group.sort_values("timestamp")
        if group["timestamp"].duplicated().any():
            excluded.add((station, pollutant))
            continue
        times = group["timestamp"].tolist()
        values = group["value"].astype(float).tolist()
        for index in range(3, len(group)):
            gap_hours = (times[index] - times[index - 1]).total_seconds() / 3600.0
            if not np.isfinite(gap_hours) or gap_hours <= 0:
                continue
            rows.append({
                "timestamp": times[index],
                "station": station,
                "pollutant": pollutant,
                "lag_1": values[index - 1],
                "lag_2": values[index - 2],
                "lag_3": values[index - 3],
                "gap_hours": gap_hours,
                "target": values[index],
            })
    samples = pd.DataFrame(rows)
    if samples.empty:
        samples = pd.DataFrame(columns=[
            "timestamp", "station", "pollutant", "lag_1", "lag_2",
            "lag_3", "gap_hours", "target",
        ])
    return samples, excluded


def run_november_model_experiment(observations, workbook_audit=None):
    """Train pooled per-pollutant models and report a chronological holdout test.

    The prediction target is the next available CPCB record for that
    station/pollutant. No hourly/daily horizon is asserted because workbook
    export cadence and timestamp semantics have not yet been verified.
    """
    samples, excluded = _build_samples(observations, workbook_audit)
    reports = []
    fitted_models = {}

    for pollutant in POLLUTANT_ALIASES:
        subset = samples[samples["pollutant"] == pollutant].copy()
        stations = sorted(subset["station"].unique().tolist())
        base = {
            "Pollutant": pollutant,
            "Stations used": len(stations),
            "Station list": ", ".join(stations) if stations else "—",
            "Samples": len(subset),
            "Excluded station/pollutant pairs": sum(
                1 for _, p in excluded if p == pollutant
            ),
        }
        unique_times = np.array(sorted(subset["timestamp"].unique()))
        if len(subset) < MIN_SAMPLES or len(stations) < 2 or len(unique_times) < 10:
            reports.append({
                **base, "Status": "Insufficient multi-station data",
                "Test MAE": None, "Persistence MAE": None,
                "MAE change vs persistence (%)": None,
                "Test RMSE": None, "Test R²": None,
                "Train rows": 0, "Validation rows": 0, "Test rows": 0,
            })
            continue

        train_end = max(1, int(len(unique_times) * 0.60))
        validation_end = max(train_end + 1, int(len(unique_times) * 0.80))
        validation_end = min(validation_end, len(unique_times) - 1)
        if train_end >= validation_end or validation_end >= len(unique_times):
            reports.append({
                **base, "Status": "Insufficient chronological split",
                "Test MAE": None, "Persistence MAE": None,
                "MAE change vs persistence (%)": None,
                "Test RMSE": None, "Test R²": None,
                "Train rows": 0, "Validation rows": 0, "Test rows": 0,
            })
            continue

        train_times = set(unique_times[:train_end])
        validation_times = set(unique_times[train_end:validation_end])
        test_times = set(unique_times[validation_end:])
        train = subset[subset["timestamp"].isin(train_times)]
        validation = subset[subset["timestamp"].isin(validation_times)]
        test = subset[subset["timestamp"].isin(test_times)]
        if min(len(train), len(validation), len(test)) == 0:
            reports.append({
                **base, "Status": "Insufficient rows in chronological folds",
                "Test MAE": None, "Persistence MAE": None,
                "MAE change vs persistence (%)": None,
                "Test RMSE": None, "Test R²": None,
                "Train rows": len(train), "Validation rows": len(validation),
                "Test rows": len(test),
            })
            continue

        x_train, y_train = _features(train), train["target"].to_numpy(float)
        x_validation, y_validation = _features(validation), validation["target"].to_numpy(float)
        candidates = {
            "Ridge": make_pipeline(StandardScaler(), Ridge(alpha=10.0)),
            "Histogram gradient boosting": HistGradientBoostingRegressor(
                max_iter=100, max_leaf_nodes=7, l2_regularization=2.0,
                random_state=42,
            ),
        }
        validation_scores = {}
        for name, candidate in candidates.items():
            candidate.fit(x_train, y_train)
            prediction = candidate.predict(x_validation)
            validation_scores[name] = float(
                np.mean(np.abs(y_validation - prediction))
            )
        selected_name = min(validation_scores, key=validation_scores.get)

        development = pd.concat([train, validation], ignore_index=True)
        final_model = candidates[selected_name]
        final_model.fit(_features(development), development["target"].to_numpy(float))
        x_test = _features(test)
        prediction = final_model.predict(x_test)
        actual = test["target"].to_numpy(float)
        persistence = test["lag_1"].to_numpy(float)
        model_mae, model_rmse, model_r2 = _metrics(actual, prediction)
        persistence_mae, _, _ = _metrics(actual, persistence)
        improvement = (
            100.0 * (persistence_mae - model_mae) / persistence_mae
            if persistence_mae > 0 else None
        )

        # Refit the selected model on the complete November sample for later
        # integration. The untouched test metrics above remain the evaluation.
        final_model.fit(_features(subset), subset["target"].to_numpy(float))
        fitted_models[pollutant] = final_model
        reports.append({
            **base, "Status": "Tested — diagnostic next-record model",
            "Selected model": selected_name,
            "Test MAE": round(model_mae, 4),
            "Persistence MAE": round(persistence_mae, 4),
            "MAE change vs persistence (%)": (
                round(improvement, 2) if improvement is not None else None
            ),
            "Test RMSE": round(model_rmse, 4),
            "Test R²": round(model_r2, 4) if model_r2 is not None else None,
            "Train rows": len(train),
            "Validation rows": len(validation),
            "Test rows": len(test),
        })

    return pd.DataFrame(reports), fitted_models
