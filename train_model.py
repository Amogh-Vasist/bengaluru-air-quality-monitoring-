
import time
import joblib
import requests
import numpy as np
import pandas as pd

from scipy.optimize import minimize
from sklearn.metrics import mean_squared_error

from spatial_features import (
    BENGALURU_STATIONS,
    build_pair_features,
    PhaseShiftCouplingModel,
)


# ---------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------

CENTRE_LAT = 12.9716
CENTRE_LON = 77.5946

WEATHER_ARCHIVE_URL = (
    "https://archive-api.open-meteo.com/v1/archive"
)

AIR_QUALITY_URL = (
    "https://air-quality-api.open-meteo.com/v1/air-quality"
)

REQUEST_TIMEOUT = 40

PM25_MODEL_FILE = "phase_shift_pm25.pkl"
PM10_MODEL_FILE = "phase_shift_pm10.pkl"


# ---------------------------------------------------------
# HISTORICAL DATA FETCHING
# ---------------------------------------------------------

def fetch_training_history(days=30):
    """
    Fetch historical hourly weather and regional PM data.

    IMPORTANT:
    Station-level PM values generated below are synthetic estimates
    derived from regional Open-Meteo CAMS data and station metadata.
    They are NOT observed CPCB/KSPCB station measurements.
    """

    if not isinstance(days, int) or days < 7 or days > 90:
        raise ValueError("days must be an integer between 7 and 90.")

    print(
        f"Fetching {days} days of historical data "
        f"for {len(BENGALURU_STATIONS)} Bengaluru reference stations..."
    )

    # Keep a small buffer because archive and air-quality datasets
    # may not have the most recent completed hours available.
    end_date = (
        pd.Timestamp.now(tz="UTC").date()
        - pd.Timedelta(days=2)
    )

    start_date = end_date - pd.Timedelta(days=days)

    session = requests.Session()

    # -----------------------------------------------------
    # 1. HISTORICAL WEATHER
    # -----------------------------------------------------

    weather_params = {
        "latitude": CENTRE_LAT,
        "longitude": CENTRE_LON,
        "start_date": str(start_date),
        "end_date": str(end_date),
        "hourly": "wind_speed_10m,wind_direction_10m",
        "timezone": "UTC",
    }

    print("Downloading historical wind data...")

    weather_response = session.get(
        WEATHER_ARCHIVE_URL,
        params=weather_params,
        timeout=REQUEST_TIMEOUT,
    )

    weather_response.raise_for_status()

    weather_json = weather_response.json()

    if "hourly" not in weather_json:
        raise ValueError(
            "Open-Meteo archive did not return hourly weather data."
        )

    weather_hourly = weather_json["hourly"]

    df_wind = pd.DataFrame({
        "timestamp": pd.to_datetime(
            weather_hourly.get("time", []),
            utc=True,
        ).tz_convert(None),
        "wind_speed": pd.to_numeric(
            weather_hourly.get("wind_speed_10m", []),
            errors="coerce",
        ),
        "wind_dir": pd.to_numeric(
            weather_hourly.get("wind_direction_10m", []),
            errors="coerce",
        ),
    })

    if df_wind.empty:
        raise ValueError("No historical wind observations were returned.")

    # -----------------------------------------------------
    # 2. HISTORICAL REGIONAL AIR QUALITY
    # -----------------------------------------------------

    print("Downloading historical regional PM2.5 and PM10 data...")

    air_params = {
        "latitude": CENTRE_LAT,
        "longitude": CENTRE_LON,
        "start_date": str(start_date),
        "end_date": str(end_date),
        "hourly": "pm2_5,pm10",
        "timezone": "UTC",
    }

    air_response = session.get(
        AIR_QUALITY_URL,
        params=air_params,
        timeout=REQUEST_TIMEOUT,
    )

    air_response.raise_for_status()

    air_json = air_response.json()

    if "hourly" not in air_json:
        raise ValueError(
            "Open-Meteo Air Quality API did not return hourly data."
        )

    air_hourly = air_json["hourly"]

    df_base = pd.DataFrame({
        "timestamp": pd.to_datetime(
            air_hourly.get("time", []),
            utc=True,
        ).tz_convert(None),
        "cams_pm25": pd.to_numeric(
            air_hourly.get("pm2_5", []),
            errors="coerce",
        ),
        "cams_pm10": pd.to_numeric(
            air_hourly.get("pm10", []),
            errors="coerce",
        ),
    })

    if df_base.empty:
        raise ValueError(
            "No historical PM2.5/PM10 observations were returned."
        )

    # -----------------------------------------------------
    # 3. MERGE WEATHER AND REGIONAL AIR QUALITY
    # -----------------------------------------------------

    df_base = df_base.merge(
        df_wind,
        on="timestamp",
        how="inner",
    )

    df_base = df_base.dropna(
        subset=[
            "cams_pm25",
            "cams_pm10",
            "wind_speed",
            "wind_dir",
        ]
    )

    if df_base.empty:
        raise ValueError(
            "No overlapping historical weather and air-quality records."
        )

    df_base = df_base.sort_values("timestamp").reset_index(drop=True)

    print(
        f"Successfully retrieved {len(df_base)} hourly regional records."
    )

    # -----------------------------------------------------
    # 4. GENERATE STATION-LEVEL TRAINING SERIES
    # -----------------------------------------------------

    print("Generating station-level training samples...")

    all_rows = []

    for station_name, metadata in BENGALURU_STATIONS.items():

        df_station = df_base[
            [
                "timestamp",
                "cams_pm25",
                "cams_pm10",
                "wind_speed",
                "wind_dir",
            ]
        ].copy()

        df_station["station"] = station_name

        hour = df_station["timestamp"].dt.hour

        rush = np.where(
            (hour.between(8, 11)) | (hour.between(17, 21)),
            1.0,
            0.3,
        )

        inversion = np.where(
            (hour >= 21) | (hour <= 6),
            1.0,
            0.0,
        )

        # These are simulated station concentrations, not
        # measured station-level pollutant observations.
        df_station["pm25"] = (
            df_station["cams_pm25"]
            * (
                0.85
                + 0.35 * metadata["comm"] * rush
                - 0.25 * metadata["tpi"] * inversion
            )
        )

        df_station["pm10"] = (
            df_station["cams_pm10"]
            * (
                0.80
                + 0.55 * metadata["dust"] * rush
                - 0.20 * metadata["tpi"] * inversion
            )
        )

        df_station["pm25"] = df_station["pm25"].clip(lower=0)
        df_station["pm10"] = df_station["pm10"].clip(lower=0)

        all_rows.append(df_station)

    df_full = pd.concat(
        all_rows,
        ignore_index=True,
    )

    df_full = df_full.dropna(
        subset=[
            "timestamp",
            "station",
            "pm25",
            "pm10",
            "cams_pm25",
            "cams_pm10",
            "wind_speed",
            "wind_dir",
        ]
    )

    df_full = df_full.sort_values(
        ["timestamp", "station"]
    ).reset_index(drop=True)

    if df_full.empty:
        raise ValueError("Training dataset is empty after preprocessing.")

    print(
        f"Training dataset ready: {len(df_full)} rows, "
        f"{df_full['timestamp'].nunique()} timestamps, "
        f"{df_full['station'].nunique()} stations."
    )

    print(
        "WARNING: Training targets are synthetic station-level estimates, "
        "not measured CPCB/KSPCB observations."
    )

    return df_full


# ---------------------------------------------------------
# BUILD PAIRWISE TRAINING SAMPLES
# ---------------------------------------------------------

def build_training_samples(df, target_col, cams_col):
    """
    Create seven-feature pairwise samples for every target station.

    The lag lookup explicitly checks whether the lagged timestamp
    exists before falling back to the current timestamp.
    """

    df = df.copy()

    df["hour"] = df["timestamp"].dt.hour

    df["residual"] = (
        df[target_col] - df[cams_col]
    )

    residual_lookup = (
        df.set_index(["station", "timestamp"])["residual"]
        .to_dict()
    )

    samples_by_station = {
        station: []
        for station in BENGALURU_STATIONS
    }

    timestamps = sorted(
        df["timestamp"].unique()
    )

    # Preserve the original sampling approach.
    # Four initial hours are skipped for lag history.
    timestamps = timestamps[4::2]

    minimum_stations = max(
        3,
        int(np.ceil(0.6 * len(BENGALURU_STATIONS))),
    )

    metadata_by_station = BENGALURU_STATIONS

    for timestamp in timestamps:

        group = df[
            df["timestamp"] == timestamp
        ]

        if len(group) < minimum_stations:
            continue

        wind_speed = float(group["wind_speed"].iloc[0])
        wind_direction = float(group["wind_dir"].iloc[0])
        hour = int(group["hour"].iloc[0])

        for target_station, target_metadata in metadata_by_station.items():

            target_key = (target_station, timestamp)

            if target_key not in residual_lookup:
                continue

            feature_list = []
            source_residuals = []
            source_station_names = []

            for source_station, source_metadata in metadata_by_station.items():

                if source_station == target_station:
                    continue

                current_key = (source_station, timestamp)

                if current_key not in residual_lookup:
                    continue

                features, lag_hours = build_pair_features(
                    target_metadata,
                    source_metadata,
                    wind_direction,
                    wind_speed,
                    hour,
                )

                lag_timestamp = (
                    pd.Timestamp(timestamp)
                    - pd.Timedelta(hours=lag_hours)
                )

                lag_key = (source_station, lag_timestamp)

                source_residual = residual_lookup.get(lag_key)

                # Explicit fallback avoids eager evaluation of a
                # dictionary default expression.
                if source_residual is None:
                    source_residual = residual_lookup[current_key]

                feature_list.append(features)
                source_residuals.append(float(source_residual))
                source_station_names.append(source_station)

            if not feature_list:
                continue

            X_pairs = np.vstack(feature_list)

            if X_pairs.shape[1] != PhaseShiftCouplingModel.N_FEATURES:
                raise ValueError(
                    "Training feature count does not match "
                    "PhaseShiftCouplingModel."
                )

            target_row = group[
                group["station"] == target_station
            ]

            if target_row.empty:
                continue

            samples_by_station[target_station].append({
                "X_pairs": X_pairs,
                "src_res": np.asarray(
                    source_residuals,
                    dtype=np.float64,
                ),
                "source_stations": tuple(source_station_names),
                "target_res": float(
                    residual_lookup[target_key]
                ),
                "cams": float(
                    target_row[cams_col].iloc[0]
                ),
                "actual": float(
                    target_row[target_col].iloc[0]
                ),
            })

    return samples_by_station


# ---------------------------------------------------------
# OPTIMISE MODEL PARAMETERS
# ---------------------------------------------------------

def fit_theta(
    train_items,
    l2_reg=0.05,
    max_iterations=500,
):
    """
    Fit the seven phase-shift parameters using BFGS and L2 regularisation.
    """

    if not train_items:
        raise ValueError(
            "No training samples available for parameter optimisation."
        )

    initial_model = PhaseShiftCouplingModel()

    initial_theta = initial_model.theta.copy()

    def objective(theta):

        model = PhaseShiftCouplingModel(theta=theta)

        squared_error = 0.0

        for item in train_items:

            weights = model.predict_weights(
                item["X_pairs"]
            )

            predicted_residual = float(
                np.dot(weights, item["src_res"])
            )

            squared_error += (
                predicted_residual - item["target_res"]
            ) ** 2

        mean_error = squared_error / len(train_items)

        regularisation = (
            l2_reg * np.sum(theta ** 2)
        )

        return mean_error + regularisation

    result = minimize(
        objective,
        initial_theta,
        method="BFGS",
        options={
            "maxiter": max_iterations,
            "gtol": 1e-6,
        },
    )

    if not np.all(np.isfinite(result.x)):
        raise RuntimeError(
            "Optimisation produced invalid model parameters."
        )

    if not np.isfinite(result.fun):
        raise RuntimeError(
            "Optimisation produced an invalid objective value."
        )

    if not result.success:
        print(
            "Optimisation warning:",
            result.message,
        )

    return PhaseShiftCouplingModel(theta=result.x)


# ---------------------------------------------------------
# LEAVE-ONE-STATION-OUT VALIDATION
# ---------------------------------------------------------

def exclude_source_station(item, excluded_station):
    """
    Remove a held-out station from every training sample's source inputs.

    Without this step, leave-one-station-out validation leaks the held-out
    station into other stations' source-residual vectors.
    """
    source_stations = item.get("source_stations")
    if source_stations is None:
        raise ValueError(
            "Training sample is missing source_stations metadata; "
            "rebuild the samples before validation."
        )

    keep = np.asarray(
        [name != excluded_station for name in source_stations],
        dtype=bool,
    )

    if not np.any(keep):
        return None

    filtered = dict(item)
    filtered["X_pairs"] = np.asarray(item["X_pairs"])[keep]
    filtered["src_res"] = np.asarray(item["src_res"])[keep]
    filtered["source_stations"] = tuple(
        name for name, retain in zip(source_stations, keep) if retain
    )
    return filtered



def train_and_validate(
    df,
    target_col="pm25",
    cams_col="cams_pm25",
    l2_reg=0.05,
):
    """
    Train and validate using Leave-One-Station-Out evaluation.

    Note:
    Because all stations are generated from a shared regional baseline,
    this evaluates the synthetic simulation framework, not real-world
    CPCB station prediction performance.
    """

    if target_col not in df.columns:
        raise ValueError(
            f"Missing training target column: {target_col}"
        )

    if cams_col not in df.columns:
        raise ValueError(
            f"Missing regional baseline column: {cams_col}"
        )

    print(
        f"\n--- {len(BENGALURU_STATIONS)}-Fold "
        f"Leave-One-Station-Out Validation "
        f"[{target_col.upper()}] ---"
    )

    samples_by_station = build_training_samples(
        df,
        target_col,
        cams_col,
    )

    for station, items in samples_by_station.items():
        print(
            f"{station:<25} | {len(items):>5} samples"
        )

    rmses = []
    fold_results = []

    # -----------------------------------------------------
    # LOSO FOLDS
    # -----------------------------------------------------

    for held_out_station in BENGALURU_STATIONS:

        training_items = []
        for station, items in samples_by_station.items():
            if station == held_out_station:
                continue
            for item in items:
                filtered_item = exclude_source_station(
                    item,
                    held_out_station,
                )
                if filtered_item is not None:
                    training_items.append(filtered_item)

        test_items = samples_by_station[held_out_station]

        if not training_items or not test_items:
            print(
                f"Skipping {held_out_station}: "
                "insufficient training or validation samples."
            )
            continue

        fold_model = fit_theta(
            training_items,
            l2_reg=l2_reg,
        )

        predictions = []
        actuals = []

        for item in test_items:

            weights = fold_model.predict_weights(
                item["X_pairs"]
            )

            predicted_residual = float(
                np.dot(weights, item["src_res"])
            )

            predicted_value = max(
                0.0,
                item["cams"] + predicted_residual,
            )

            predictions.append(predicted_value)
            actuals.append(item["actual"])

        rmse = float(
            np.sqrt(
                mean_squared_error(
                    actuals,
                    predictions,
                )
            )
        )

        rmses.append(rmse)

        fold_results.append({
            "station": held_out_station,
            "samples": len(test_items),
            "rmse": rmse,
        })

        print(
            f"Unseen Station: {held_out_station:<24} "
            f"| RMSE: {rmse:7.2f} µg/m³ "
            f"| Samples: {len(test_items)}"
        )

    # -----------------------------------------------------
    # VALIDATION SUMMARY
    # -----------------------------------------------------

    if rmses:
        print(
            f"\nMean LOSO RMSE ({target_col.upper()}): "
            f"{np.mean(rmses):.2f} µg/m³"
        )

        print(
            f"Median LOSO RMSE ({target_col.upper()}): "
            f"{np.median(rmses):.2f} µg/m³"
        )

    else:
        print(
            "WARNING: No valid LOSO folds were completed."
        )

    # -----------------------------------------------------
    # FINAL MODEL USING ALL AVAILABLE STATIONS
    # -----------------------------------------------------

    all_items = [
        item
        for items in samples_by_station.values()
        for item in items
    ]

    if not all_items:
        raise ValueError(
            f"No valid training samples generated for {target_col}. "
            "Check API data availability and preprocessing."
        )

    final_model = fit_theta(
        all_items,
        l2_reg=l2_reg,
    )

    print(
        f"\nLearned Phase-Shift Weights "
        f"({target_col.upper()}):"
    )

    print(
        np.round(final_model.theta, 4)
    )

    print(
        f"Final training samples: {len(all_items)}"
    )

    return final_model


# ---------------------------------------------------------
# MAIN TRAINING PIPELINE
# ---------------------------------------------------------

if __name__ == "__main__":

    start_time = time.time()

    print("=" * 65)
    print("BENGALURU AIR-AWARE TRAFFIC CONTROL")
    print("SEVEN-FEATURE PHASE-SHIFT MODEL TRAINING")
    print("=" * 65)

    try:

        # 1. Fetch historical regional data and build simulations.
        history = fetch_training_history(days=30)

        # 2. Train PM2.5 phase-shift model.
        print("\nTraining PM2.5 model...")

        model_pm25 = train_and_validate(
            history,
            target_col="pm25",
            cams_col="cams_pm25",
        )

        # 3. Train PM10 phase-shift model.
        print("\nTraining PM10 model...")

        model_pm10 = train_and_validate(
            history,
            target_col="pm10",
            cams_col="cams_pm10",
        )

        # 4. Save model objects in the format expected by app.py.
        joblib.dump(
            model_pm25,
            PM25_MODEL_FILE,
        )

        joblib.dump(
            model_pm10,
            PM10_MODEL_FILE,
        )

        elapsed = time.time() - start_time

        print("\n" + "=" * 65)
        print("TRAINING COMPLETED SUCCESSFULLY")
        print("=" * 65)

        print(f"Saved: {PM25_MODEL_FILE}")
        print(f"Saved: {PM10_MODEL_FILE}")
        print(f"Elapsed time: {elapsed / 60:.2f} minutes")

        print(
            "\nIMPORTANT: These models were trained using "
            "synthetic station-level targets derived from "
            "regional Open-Meteo data."
        )

    except Exception as error:

        print("\nTRAINING FAILED")
        print(f"Reason: {error}")

        raise
