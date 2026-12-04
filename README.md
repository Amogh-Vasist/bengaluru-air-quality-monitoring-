# Bengaluru KSPCB CAAQMS Air Quality Monitor

A Streamlit dashboard restricted to government-recorded observations from
**exactly 11 KSPCB-operated Bengaluru Continuous Ambient Air Quality
Monitoring Stations (CAAQMS)**.

## Run locally

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
streamlit run app.py
```

## Streamlit Community Cloud

1. Deploy this repository and select `app.py` as the main file.
2. Add `DATA_GOV_API_KEY` under Manage app → Settings → Secrets.
3. Restart the app after changing the secret.

The dashboard queries the government air-quality resource and applies a strict
allowlist for the 11 KSPCB Bengaluru stations. It supports the government's
`avg_value` field and the older `pollutant_avg` field.

## Station scope

1. City Railway Station (Majestic)
2. Nisarga Bhavan (Saneguruvanahalli)
3. Veterinary College (Hebbal)
4. Shalini Ground (Jayanagar 5th Block)
5. KAVIKA (Mysore Road)
6. NIMHANS (Hombegowda Nagar)
7. HSR Layout (Central Silk Board)
8. Jigani Industrial Area (Anekal)
9. RV College of Engineering (Kengeri)
10. Kasturinagar (RTO)
11. NTTF (Peenya Industrial Area)

CPCB-operated stations, including BTM Layout and CPCB Peenya, are excluded.

## Data integrity rules

- Only source-reported government station observations are displayed.
- Missing observations remain blank or unavailable; the app does not fill
  gaps with Open-Meteo, nearby stations, synthetic readings, or forecasts.
- The source timestamp is shown with the observation.
- The dashboard does not calculate an official CPCB AQI from an incomplete
  pollutant set.
- A connection failure is reported as a feed failure; it is not presented as
  proof that the API key is invalid.

## Model status

The previous trainer created synthetic station-level targets from regional
Open-Meteo estimates. That training script is now disabled so it cannot create
model artifacts that might be mistaken for models trained on measured KSPCB
data. Corridor predictions remain out of scope until a verified historical
dataset for these same 11 KSPCB stations is available and a proper
time-ordered validation process is implemented.

## Tests

```bash
python -m unittest discover -s tests -v
```
