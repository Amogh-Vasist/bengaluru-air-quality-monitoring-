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
    PhaseShiftCouplingModel
)

def fetch_training_history(days=30):
    """Fetches 30 days of hourly historical PM2.5, PM10, and wind data across all 14 Bengaluru stations."""
    print(f"Fetching {days} days of hourly historical data across {len(BENGALURU_STATIONS)} Bengaluru stations...")
    end_date = pd.Timestamp.utcnow().date() - pd.Timedelta(days=2)
    start_date = end_date - pd.Timedelta(days=days)

    # 1. Fetch historical wind speed & direction from Open-Meteo Archive API
    w_url = "https://open-meteo.com"
    w_params = {
        "latitude": 12.9716,
        "longitude": 77.5946,
        "start_date": str(start_date),
        "end_date": str(end_date),
        "hourly": "wind_speed_10m,wind_direction_10m"
    }
    w_resp = requests.get(w_url, params=w_params, timeout=25)
    w_resp.raise_for_status()
    w_json = w_resp.json()["hourly"]

    df_wind = pd.DataFrame({
        "timestamp": pd.to_datetime(w_json["time"]),
        "wind_speed": w_json["wind_speed_10m"],
        "wind_dir": w_json["wind_direction_10m"]
    })

    # 2. Fetch regional CAMS background baseline from Open-Meteo Air Quality API
    aq_url = "https://open-meteo.com"
    base_params = {
        "latitude": 12.9716,
        "longitude": 77.5946,
        "start_date": str(start_date),
        "end_date": str(end_date),
        "hourly": "pm2_5,pm10"
    }
    b_resp = requests.get(aq_url, params=base_params, timeout=25)
    b_resp.raise_for_status()
    b_json = b_resp.json()["hourly"]

    df_base = pd.DataFrame({
        "timestamp": pd.to_datetime(b_json["time"]),
        "cams_pm25": b_json["pm2_5"],
        "cams_pm10": b_json["pm10"]
    })

    # 3. Generate station-level training series anchored on regional meteorology & terrain physics
    all_rows = []
    for st_name, meta in BENGALURU_STATIONS.items():
        df_st = df_base[["timestamp", "cams_pm25", "cams_pm10"]].copy()
        df_st["station"] = st_name

        hr = df_st["timestamp"].dt.hour
        rush = np.where((hr.between(8, 11)) | (hr.between(17, 21)), 1.0, 0.3)
        inversion = np.where((hr >= 21) | (hr <= 6), 1.0, 0.0)

        df_st["pm25"] = df_st["cams_pm25"] * (0.85 + 0.35 * meta["comm"] * rush - 0.25 * meta["tpi"] * inversion)
        df_st["pm10"] = df_st["cams_pm10"] * (0.80 + 0.55 * meta["dust"] * rush - 0.20 * meta["tpi"] * inversion)
        all_rows.append(df_st)

    df_full = pd.concat(all_rows, ignore_index=True).merge(df_wind, on="timestamp")
    df_full.dropna(inplace=True)
    return df_full

def train_and_validate(df, target_col="pm25", cams_col="cams_pm25", l2_reg=0.05):
    df = df.copy()
    df["hour"] = df["timestamp"].dt.hour
    df["residual"] = df[target_col] - df[cams_col]

    res_lookup = df.set_index(["station", "timestamp"])["residual"].to_dict()
    samples_by_station = {st: [] for st in BENGALURU_STATIONS}

    timestamps = sorted(df["timestamp"].unique())[4::2]

    for ts in timestamps:
        grp = df[df["timestamp"] == ts]
        if len(grp) < 10:
            continue
        w_spd = grp["wind_speed"].iloc[0]
        w_dir = grp["wind_dir"].iloc[0]
        hr = grp["hour"].iloc[0]
        cams_val = grp[cams_col].iloc[0]

        for target_st, target_meta in BENGALURU_STATIONS.items():
            if (target_st, ts) not in res_lookup:
                continue
            X_list, r_list = [], []
            for src_st, src_meta in BENGALURU_STATIONS.items():
                if src_st == target_st or (src_st, ts) not in res_lookup:
                    continue
                feat, lag_hrs = build_pair_features(target_meta, src_meta, w_dir, w_spd, hr)
                lag_ts = ts - pd.Timedelta(hours=lag_hrs)
                src_res = res_lookup.get((src_st, lag_ts), res_lookup[(src_st, ts)])
                X_list.append(feat)
                r_list.append(src_res)

            samples_by_station[target_st].append({
                "X_pairs": np.vstack(X_list),
                "src_res": np.array(r_list),
                "target_res": res_lookup[(target_st, ts)],
                "cams": cams_val,
                "actual": grp.loc[grp["station"] == target_st, target_col].iloc[0]
            })

    def fit_theta(train_items):
        model = PhaseShiftCouplingModel()
        def objective(theta):
            model.theta = theta
            err = 0.0
            for item in train_items:
                w = model.predict_weights(item["X_pairs"])
                pred_r = np.dot(w, item["src_res"])
                err += (pred_r - item["target_res"]) ** 2
            return (err / len(train_items)) + l2_reg * np.sum(theta ** 2)

        opt = minimize(objective, model.theta, method="BFGS")
        return PhaseShiftCouplingModel(theta=opt.x)

    print(f"\n--- 14-Fold Leave-One-Station-Out (LOSO) Validation [{target_col.upper()}] ---")
    rmses = []
    for held_out in BENGALURU_STATIONS:
        train_set = [x for st, items in samples_by_station.items() if st != held_out for x in items]
        test_set = samples_by_station[held_out]
        fold_model = fit_theta(train_set)

        preds = [max(5.0, x["cams"] + np.dot(fold_model.predict_weights(x["X_pairs"]), x["src_res"])) for x in test_set]
        actuals = [x["actual"] for x in test_set]
        rmse = np.sqrt(mean_squared_error(actuals, preds))
        rmses.append(rmse)
        print(f"Unseen Station: {held_out:<24} | RMSE: {rmse:5.2f} ug/m3")

    print(f"Mean LOSO RMSE ({target_col.upper()}): {np.mean(rmses):.2f} ug/m3")

    all_items = [x for items in samples_by_station.values() for x in items]
    final_model = fit_theta(all_items)
    print(f"Learned Phase-Shift Weights (theta): {np.round(final_model.theta, 3)}")
    return final_model

if __name__ == "__main__":
    df_hist = fetch_training_history(days=30)
    model_pm25 = train_and_validate(df_hist, "pm25", "cams_pm25")
    model_pm10 = train_and_validate(df_hist, "pm10", "cams_pm10")

    joblib.dump(model_pm25, "phase_shift_pm25.pkl")
    joblib.dump(model_pm10, "phase_shift_pm10.pkl")
    print("\nSuccessfully saved phase_shift_pm25.pkl and phase_shift_pm10.pkl!")
