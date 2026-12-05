# CPCB live station feed

## Source and endpoint

The app's live connector calls CPCB's public Central Control Room dashboard
parameter endpoint (hosted at `airquality.cpcb.gov.in`):

https://airquality.cpcb.gov.in/aqi_dashboard/aqi_all_Parameters

The request uses the CPCB station ID and an hour timestamp. The legacy dashboard
request expects the India-local wall-clock hour in a string formatted as
`YYYY-MM-DDTHH:00:00Z`; the `Z` suffix is part of the dashboard convention, not
a reason to convert the hour to UTC. Converting 10:00 IST to 04:30Z/05:00Z
would query the wrong hour. The response is base64-encoded JSON in the
dashboard's current browser-facing implementation.
The endpoint and response schema are not a versioned public API contract; this
connector therefore validates the response shape and reports per-station
errors rather than assuming every request succeeded.

The implementation was cross-checked against the public CPCB dashboard
workflow and independently maintained client documentation. The measurements
still come directly from CPCB's own domain; no aggregator is used as a data
source. If CPCB changes this internal dashboard endpoint, the connector will
show the affected station as unavailable.

## Stations

The connector uses the CPCB station IDs already recorded in
station_metadata.py for the eight workbook stations. It queries each station
separately and does not infer station availability from the static registry.

## What the dashboard displays

- Pollutant metrics returned by CPCB, preserving the CPCB metric name and
  reported average/minimum/maximum fields.
- CPCB's station last-update field, where supplied.
- Recent chart points, where the response includes chartData.
- A station-level status row. Failed or empty responses are marked unavailable.

These values are labelled as CPCB dashboard metrics, not raw 15-minute
instrument observations. The CPCB transmission protocol specifies 15-minute
averaged records at station level, but this dashboard endpoint may expose
aggregated metrics. Do not feed these values into the rolling-window builder
or AI training pipeline until the metric averaging semantics are confirmed.

## Refresh and reliability

The Streamlit page fetches only after the user presses the refresh button.
There is no background polling. Each station request has a timeout and fails
independently, so one unavailable station does not hide other station results.
Requests verify TLS certificates by default and retry with verification disabled
only if CPCB raises an SSL certificate error. No missing value is imputed and
no substitute source is queried.

## References

- CPCB live dashboard: https://app.cpcbccr.com/AQIIndia
- CPCB Central Control Room: https://app.cpcbccr.com/ccr/
- CPCB CAAQM transmission protocol: https://app.cpcbccr.com/ccr_docs/Protocol_CAAQM.pdf
