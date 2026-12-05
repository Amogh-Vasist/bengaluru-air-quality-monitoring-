# Phase-Shift V1 — mathematical specification

**Status: research prototype.** This is a low-parameter, transport-informed, residual-correction spatiotemporal model. It is not an ST-GNN, not a validated forecaster, and is not connected to the dashboard.

## 1. Objective

Forecast PM2.5 and PM10 concentrations at each of the eight monitoring stations by combining (a) each station's own temporal behaviour and (b) delayed deviations observed at other stations. Eight sites motivate a compact model, but do not prove better generalisation. Chronological evaluation must establish whether the spatial correction adds value.

Road-level estimation is a later, separate downscaling stage. A station forecast is not a road measurement.

## 2. Notation and core equation

Let (Y_{i,p,t}) be pollutant (p) measured at source station (i) and time (t). Let (B_{j,p,t+h}) be the local baseline for target station (j), forecast horizon (h). Define baseline residual (R_{i,p,t}=Y_{i,p,t}-\widehat Y^{base}_{i,p,t}). Let (L_{ij,t}) be the source-to-target delay in hours and (w_{ij,p,h}) the learned coupling.

\[
\boxed{\widehat Y_{j,p,t+h}=B_{j,p,t+h}+\sum_{i\ne j}w_{ij,p,h}R_{i,p,t+h-L_{ij,t}}}
\]

The baseline captures local persistence/temporal structure. The second term corrects it using neighbouring stations' delayed deviations. Only inputs available at forecast issue time may be used. If a lagged source time lies in the future relative to issue time, use a recursively generated source forecast or omit that term—never read future observations. Retain the unclipped prediction for diagnostics and report \(\max(0,\widehat Y)\) as the physical concentration output.

## 3. Local baseline

Start with:
- persistence: \(B_{t+1}=Y_t\);
- seasonal naive: \(B_{t+1}=Y_{t-23}\) for hourly data, only if the exact reference exists;
- optional small regularised autoregression with a predeclared lag set (e.g. 1, 2, 3, 24 hours).

Fit each station/pollutant separately within each training fold. Do not impute missing labels. Generate spatial-training residuals with rolling-origin or out-of-fold baseline predictions; in-sample residuals from an overfit baseline can create spurious coupling.

## 4. Hybrid delay estimation

### 4.1 Physical route

For verified coordinates, calculate great-circle distance (d_{ij}) and source-to-target bearing \(\beta_{ij}\). Meteorological wind direction is conventionally the direction FROM which wind blows:
\[
\theta_{to}=(\theta_{from}+180^\circ)\bmod360^\circ,\quad
a_{ij,t}=\cos(\beta_{ij}-\theta_{to})
\]
When wind is above a predeclared calm threshold and alignment (a) exceeds a minimum:
\[
v^{along}_{ij,t}=s_t a_{ij,t},\quad
\tau_{ij,t}=d_{ij}/v^{along}_{ij,t},\quad
L_{ij,t}=\operatorname{round}(\tau_{ij,t}/1h)
\]
Use consistent units (km and km/h, or metres and m/s), cap the lag to a predeclared small maximum, and log clipping. If wind is calm, missing, stale, or points away, physical lag is unavailable—not automatically zero. This is a simplified advection proxy, not an atmospheric dispersion model.

### 4.2 Empirical fallback

Within the current training fold only:
\[
r_{ij}(\ell)=\operatorname{corr}(R_i(t-\ell),R_j(t)),\quad
\ell\in\{0,\ldots,L_{max}\}
\]
Choose the lag with strongest positive correlation if the paired sample count is sufficient. If no stable positive association exists, omit that source. This is predictive association, not proof of physical transport or causality. Re-estimate lag independently inside every fold; never use validation/test data for lag selection.

### 4.3 Hybrid rule

For each pair/time: use a physical lag when verified coordinates and approved contemporaneous wind pass quality checks; otherwise use a training-fold empirical lag; otherwise omit the pair. Store the method and a reliability diagnostic. V1 does not blindly average physical and empirical delays.

## 5. Coupling estimation

For target (j), build columns (X_{t,i}=R_i(t-L_{ij})) and target (y_t=R_j(t)). Fit ridge regression:
\[
\widehat{\mathbf w}=\arg\min_{\mathbf w}
\left[\sum_t(y_t-X_t\mathbf w)^2+\lambda\|\mathbf w\|_2^2\right]
\]
Then constrain total absolute influence:
\[
\mathbf w^*=\mathbf w\min\left(1,\frac{\rho}{\sum_i|w_i|}\right),\quad0<\rho\le1
\]
Choose \(\lambda\) and \(\rho\) on validation data only. Initial code defaults are conservative engineering safeguards, not scientifically established constants. Report sample counts and coefficients by target/pollutant/horizon.

## 6. Data and leakage policy

- Fit PM2.5 and PM10 independently.
- Do not impute missing target observations or silently replace missing source residuals with zero.
- Resolve conflicting duplicate rows against the original CPCB workbook before training.
- Confirm units, timezone, hourly aggregation from CPCB's 15-minute source protocol, and any calibration/maintenance flags.
- Do not use legacy hand-assigned terrain/dust/commuting scores or default coefficient vectors; they are not verified CPCB measurements.
- Six station coordinate records are supplied from the Government of India OGD visualization and recorded separately from CPCB station-ID provenance. Cross-check station identity/current operation before physical wind transport; Peenya and Hombegowda Nagar remain unresolved. Physical wind inputs must have approved provenance, units, timestamps, and quality controls. No external meteorology is silently introduced.
- Do not train on the dashboard's PM-only indicative AQI.

## 7. Parameter estimation procedure

For every chronological fold and pollutant:
1. Split timestamps chronologically before feature/lag selection.
2. Fit local baselines on training data only.
3. Generate rolling-origin/out-of-fold training residuals.
4. Estimate empirical lags from training residuals only.
5. Compute physical lags only when verified coordinates and approved wind are available.
6. Align lagged source residuals with target residuals.
7. Fit ridge couplings over a small predeclared alpha grid.
8. Select alpha and influence cap on validation data.
9. Refit on train+validation, then evaluate once on untouched test.
10. Save dates, versions, input provenance, lags, coefficients and coverage.

## 8. Validation

Use expanding-window rolling-origin evaluation with disjoint chronological
test windows; never random shuffling. The implemented evaluator partitions
the final holdout into multiple windows and refits lags/couplings per fold. Compare persistence, seasonal naive (when valid), local autoregression, and Phase-Shift. Report MAE and RMSE separately by station, pollutant and horizon, along with sample counts, coverage, bias and improvement (including negative improvement) over the local baseline. Examine high-pollution episodes only when sample size supports it.

Require repeatable improvement over multiple chronological windows without unacceptable station-specific degradation. Report each fold separately and inspect variability; a single split is not
evidence. One month of hourly data is a prototype dataset, not enough to establish robust generalisation or commercial readiness.

## 9. Uncertainty and dashboard gates

Initially evaluate offline only. Before showing forecasts, implement time-aware prediction intervals, stale-input checks, coverage diagnostics, model version and forecast horizon display. Suppress forecasts when required inputs are absent or stale. AQI categories must follow applicable CPCB rules and pollutant-validity requirements.

## 10. Road-level estimation (later V1.5)

Represent road segments (r\in\mathcal R). A candidate station-anchored downscaling equation is:
\[
\widehat Y_r(t)=\sum_{i\in\mathcal S}q_{ri}(t)\widehat Y_i(t)+g_r(t),
\quad q_{ri}\ge0,\quad\sum_iq_{ri}=1
\]
Here (q_{ri}) are spatial weights derived from verified geometry and a validated distance/transport kernel. The road adjustment (g_r) must remain zero/omitted until defensible measured road covariates (e.g. traffic/emissions) are available. Do not extrapolate outside a validated support radius; report nearest-station distance and uncertainty; withhold unsupported estimates. Validate against independent roadside observations not used for fitting. Label outputs as modelled estimates, never CPCB road measurements. A road GNN is unnecessary until adequate road-level labels exist.

## 11. Current code mapping

`phase_shift.py` provides tested primitives for coordinate/bearing validation, physical lag with calm/misaligned fallback, training-only empirical lag estimation, lagged residual design, ridge coupling with an L1 influence cap, residual correction, persistence/seasonal-naive baselines, chronological splitting, and MAE/RMSE. `phase_shift_network.py` separately builds the six-node geometry graph from supplied OGD coordinate records. `phase_shift_trainer.py` provides an offline evaluator but is not wired to `app.py`, does not fetch weather, and does not train automatically on workbook data.

## 12. Readiness gates before any public forecast

Resolve workbook units/timezone/cadence and duplicate conflicts; cross-check the six supplied coordinate records against station identities and resolve Peenya/Hombegowda; approve and validate wind data before physical lags; run the offline evaluator only after CPCB export semantics are confirmed; establish training-only residuals and lag selection; pass leakage tests; show reproducible baseline improvements across multiple chronological windows; and implement calibrated uncertainty/staleness safeguards. Road estimates additionally require independent spatial validation.
