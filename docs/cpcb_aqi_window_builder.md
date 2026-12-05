# Guarded CPCB AQI window builder

The module cpcb_aqi_windows.py converts parsed station/pollutant observations
into the input shape expected by cpcb_aqi.calculate_cpcb_aqi.

## Safety contract

The builder refuses to run unless the caller supplies an explicitly reviewed
CPCBSourceSemantics record containing an IANA source timezone, timestamp
interval convention, verified 60-minute cadence, confirmation that values are
hourly mean concentrations (not CPCB running averages), partial-hour policy,
all eight AQI units, and a CPCB evidence reference plus review summary.

The object is a machine-readable gate, not evidence by itself. Do not populate
it from assumptions or timestamp spacing alone. The repository's current CPCB
export metadata remains unverified, so this builder must not yet be connected
to supplied workbooks or the Streamlit dashboard.

## Window rules

- Interval-start timestamps are shifted forward by one hour to the time the
  complete interval becomes available. Interval-end labels are used as-is.
- 24-hour pollutants use valid hourly values in the trailing 24-hour window;
  at least 16 distinct valid hourly observations are required.
- CO and O3 use a trailing 8-hour mean. This implementation conservatively
  requires all eight hourly values in that window, as well as at least 16
  valid hours in the trailing 24 hours.
- O3's one-hour exception value is emitted only when an observation is
  available at the exact issue time.
- Duplicate hourly records, non-hour-aligned timestamps, unsafe timezone
  localization, negative values and non-finite values are rejected. Missing
  values are not imputed.

The complete-eight-hour rule is a conservative implementation guard, not a
claim that CPCB's minimum-valid-data rule for every 8-hour window is exactly
eight hours. Relax it only after confirming the applicable CPCB specification.

## Tests

Run:
python -m unittest discover -s tests -p 'test_cpcb_aqi_windows.py' -v
