"""Auditable low-parameter Phase-Shift V1 primitives; not a live forecaster."""
from __future__ import annotations
from dataclasses import dataclass
from typing import Mapping, Sequence
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error

@dataclass(frozen=True)
class PairLag:
    lag_hours: int
    method: str
    confidence: float
    wind_alignment: float | None = None

def _finite(x):
    try: return x is not None and np.isfinite(float(x))
    except (TypeError, ValueError): return False

def haversine_distance_and_bearing(slat, slon, tlat, tlon):
    if not all(_finite(x) for x in (slat, slon, tlat, tlon)):
        raise ValueError("Coordinates must be finite numbers.")
    if not (-90 <= float(slat) <= 90 and -90 <= float(tlat) <= 90
            and -180 <= float(slon) <= 180 and -180 <= float(tlon) <= 180):
        raise ValueError("Coordinates are outside latitude/longitude bounds.")
    p1, p2 = np.radians([slat, tlat])
    dp, dl = np.radians(tlat-slat), np.radians(tlon-slon)
    a = np.sin(dp/2)**2 + np.cos(p1)*np.cos(p2)*np.sin(dl/2)**2
    d = 2*6371.0088*np.arctan2(np.sqrt(a), np.sqrt(1-a))
    y = np.sin(dl)*np.cos(p2)
    x = np.cos(p1)*np.sin(p2)-np.sin(p1)*np.cos(p2)*np.cos(dl)
    return float(d), float((np.degrees(np.arctan2(y,x))+360)%360)

def estimate_physical_lag(slat, slon, tlat, tlon, wind_speed_mps, wind_from_deg,
                          *, max_lag_hours=6, min_alignment=0.25, calm_wind_mps=0.5):
    """Wind direction is meteorological FROM; missing/calm/misaligned wind => None."""
    if not _finite(wind_speed_mps) or not _finite(wind_from_deg): return None
    speed = float(wind_speed_mps)
    if speed < 0: raise ValueError("Wind speed cannot be negative.")
    if speed < calm_wind_mps: return None
    distance, bearing = haversine_distance_and_bearing(slat, slon, tlat, tlon)
    wind_to = (float(wind_from_deg)+180)%360
    delta = np.radians((bearing-wind_to+180)%360-180)
    alignment = float(np.cos(delta))
    if alignment < min_alignment: return None
    along_kmh = speed*3.6*alignment
    if along_kmh <= 0: return None
    lag = int(np.clip(np.rint(distance/along_kmh), 0, max_lag_hours))
    return PairLag(lag, "physical_wind", alignment, alignment)

def estimate_empirical_lag(source_residuals: Sequence[float], target_residuals: Sequence[float],
                           *, max_lag_hours=6, min_pairs=24):
    """Training-fold-only cross-correlation: source(t-L) versus target(t)."""
    x = np.asarray(source_residuals, float).reshape(-1)
    y = np.asarray(target_residuals, float).reshape(-1)
    if x.size != y.size: raise ValueError("Residual arrays must be time-aligned.")
    if max_lag_hours < 0 or min_pairs < 3: raise ValueError("Invalid lag settings.")
    candidates=[]
    for lag in range(min(max_lag_hours, max(0, x.size-min_pairs))+1):
        a, b = (x[:-lag], y[lag:]) if lag else (x, y)
        ok=np.isfinite(a)&np.isfinite(b)
        if ok.sum()<min_pairs: continue
        a,b=a[ok],b[ok]
        if np.std(a)==0 or np.std(b)==0: continue
        corr=float(np.corrcoef(a,b)[0,1])
        if np.isfinite(corr) and corr>0: candidates.append((corr,lag,int(ok.sum())))
    if not candidates: return None
    corr,lag,n=max(candidates,key=lambda z:(z[0],-z[1]))
    return PairLag(lag,"empirical_training_correlation",corr*n/(n+24.0))

def build_lagged_residual_design(residuals: pd.DataFrame, target_station: str,
                                 source_lags: Mapping[str,int]):
    """Create X(t)=source residual(t-L), y(t)=target residual(t), from training data only."""
    required={"timestamp","station","residual"}
    if not required.issubset(residuals.columns): raise ValueError(f"Need columns {sorted(required)}.")
    f=residuals[["timestamp","station","residual"]].copy()
    f["timestamp"]=pd.to_datetime(f.timestamp,errors="coerce")
    f["residual"]=pd.to_numeric(f.residual,errors="coerce")
    f=f.dropna(subset=["timestamp","residual"])
    if f.duplicated(["timestamp","station"]).any(): raise ValueError("Duplicate station/timestamp rows.")
    p=f.pivot(index="timestamp",columns="station",values="residual").sort_index()
    if target_station not in p: raise ValueError("Target station absent.")
    y=p[target_station].rename("target_residual")
    cols={}
    for source,lag in source_lags.items():
        if source==target_station: raise ValueError("Target cannot be its own source.")
        if source not in p: continue
        if int(lag)!=lag or lag<0: raise ValueError("Lags must be non-negative whole hours.")
        shifted=p[source].copy()
        shifted.index=shifted.index+pd.Timedelta(hours=int(lag))
        cols[f"{source}__lag_{int(lag)}h"]=shifted
    if not cols: return pd.DataFrame(index=y.index),y
    aligned=pd.DataFrame(cols).join(y,how="inner").dropna()
    return aligned.drop(columns="target_residual"),aligned["target_residual"]

def fit_residual_couplings(X: pd.DataFrame, y: pd.Series, *, alpha=10.0, max_total_abs_weight=0.6):
    """Ridge fit followed by an L1 influence cap; tune alpha/cap on validation only."""
    if alpha<=0 or not 0<max_total_abs_weight<=1: raise ValueError("Invalid regularisation/cap.")
    if X.empty: return {}
    if len(X)!=len(y) or len(X)<3: raise ValueError("Insufficient aligned residual rows.")
    model=Ridge(alpha=alpha,fit_intercept=False).fit(X.to_numpy(float),y.to_numpy(float))
    coef=np.asarray(model.coef_,float)
    norm=np.abs(coef).sum()
    if norm>max_total_abs_weight: coef*=max_total_abs_weight/norm
    return {str(k):float(v) for k,v in zip(X.columns,coef)}

def apply_residual_correction(baseline_prediction: float, lagged_source_residuals: Mapping[str,float],
                              couplings: Mapping[str,float]):
    if not _finite(baseline_prediction): raise ValueError("Baseline must be finite.")
    correction=0.0
    for name,weight in couplings.items():
        value=lagged_source_residuals.get(name)
        if value is None or not _finite(value): continue
        if not _finite(weight): raise ValueError("Weights must be finite.")
        correction+=float(weight)*float(value)
    return float(baseline_prediction+correction)

def persistence_forecast(history: Sequence[float]):
    v=np.asarray(history,float).reshape(-1); v=v[np.isfinite(v)]
    if not v.size: raise ValueError("No valid history for persistence.")
    return float(v[-1])

def seasonal_naive_forecast(history: Sequence[float], *, period=24):
    v=np.asarray(history,float).reshape(-1)
    if period<=0 or v.size<period or not np.isfinite(v[-period]):
        raise ValueError("Missing/insufficient seasonal reference.")
    return float(v[-period])

def chronological_split(frame: pd.DataFrame, *, timestamp_column="timestamp",
                        validation_fraction=0.2,test_fraction=0.2):
    if timestamp_column not in frame: raise ValueError("Timestamp column missing.")
    if not (0<validation_fraction<1 and 0<test_fraction<1
            and validation_fraction+test_fraction<1): raise ValueError("Invalid split fractions.")
    f=frame.copy(); f[timestamp_column]=pd.to_datetime(f[timestamp_column],errors="coerce")
    if f[timestamp_column].isna().any(): raise ValueError("Invalid timestamps.")
    times=np.array(sorted(f[timestamp_column].unique()))
    if len(times)<10: raise ValueError("Need at least ten unique timestamps.")
    a=int(len(times)*(1-validation_fraction-test_fraction))
    b=int(len(times)*(1-test_fraction))
    return tuple(f[f[timestamp_column].isin(set(part))].copy()
                 for part in (times[:a],times[a:b],times[b:]))

def regression_metrics(actual, predicted):
    y=np.asarray(actual,float).reshape(-1); p=np.asarray(predicted,float).reshape(-1)
    if y.size!=p.size: raise ValueError("Actual/predicted lengths differ.")
    ok=np.isfinite(y)&np.isfinite(p)
    if not ok.any(): raise ValueError("No finite evaluation pairs.")
    return {"n":int(ok.sum()),"mae":float(mean_absolute_error(y[ok],p[ok])),
            "rmse":float(np.sqrt(mean_squared_error(y[ok],p[ok])))}
