# CPCB AQI calculation core

## Scope

`cpcb_aqi.py` implements the eight CPCB pollutant breakpoint mappings, pollutant sub-index interpolation, and the composite-AQI eligibility rule. It is a calculation core only; it is not yet connected to the Streamlit dashboard or the raw workbook time series.

Official references:

- [CPCB: About National Air Quality Index](https://airquality.cpcb.gov.in/ccr_docs/About_AQI.pdf) — the eight pollutants, concentration breakpoints, units and averaging windows.
- [CPCB: How is AQI calculated?](https://www.cpcb.nic.in/displaypdf.php?id=bmF0aW9uYWwtYWlyLXF1YWxpdHktaW5kZXgvSG93X0FRSV9DYWxjdWxhdGVkLnBkZg%3D%3D) — sub-index interpolation, minimum 16 hours of data, minimum three pollutants including PM2.5 or PM10, and running-average basis.

## Calculation rules implemented

- PM2.5, PM10, NO2, SO2, NH3 and Pb use 24-hour concentration averages.
- CO and O3 use 8-hour concentration averages.
- A pollutant sub-index is withheld unless at least 16 valid hourly observations are reported for the preceding 24-hour period.
- The composite AQI is withheld unless at least three valid pollutant sub-indices exist, including PM2.5 or PM10.
- The composite AQI is the highest valid pollutant sub-index; the corresponding pollutant is returned as the dominant pollutant.
- The AQI is capped at 500 (Severe); the code does not extrapolate beyond that scale.
- If the O3 8-hour mean exceeds 208 µg/m3, the CPCB high-ozone exception uses a supplied 1-hour concentration for the mathematical sub-index. If that value is not supplied, the O3 sub-index is withheld.

The module expects pollutant concentrations that have already been averaged over the appropriate window. Its input also includes the valid-hour count in the preceding 24 hours. It does not calculate rolling averages from workbook rows, infer missing hours, or assume a timezone.

## API example

```python
from cpcb_aqi import calculate_cpcb_aqi

result = calculate_cpcb_aqi({
    "PM2.5": {"concentration": 45.0, "valid_hours": 24},
    "PM10": {"concentration": 80.0, "valid_hours": 24},
    "NO2": {"concentration": 120.0, "valid_hours": 20},
    "CO": {"concentration": 0.8, "valid_hours": 22},
    "O3": {"concentration": 60.0, "valid_hours": 18},
})
```

For CO, concentration is in mg/m3. All other pollutant concentrations are in µg/m3. `valid_hours` is the count of valid hourly observations in the preceding 24-hour period, not the number of rows in an arbitrary workbook sheet.

## Integration is deliberately gated

The current CPCB workbook metadata does not yet establish the exact meaning of the exported values, the timestamp interval convention, or whether values are raw concentrations or already-running averages. The dashboard must not pass workbook values directly into this calculator until those facts are confirmed and the correct averaging windows can be constructed without double-averaging.

The current app therefore continues to label its PM-only indicator as indicative and does not present this calculation core as a verified live CPCB AQI. Once the export semantics are verified, a separate integration step can construct the required rolling windows, apply coverage checks, and display a composite AQI only when the CPCB eligibility conditions are met.

## Tests

`python -m unittest discover -s tests -p 'test_cpcb_aqi.py' -v`

Tests cover all eight pollutant breakpoints, interpolation, invalid concentrations, the 16-hour threshold, the three-pollutant/PM composite requirement, maximum-sub-index selection, the O3 high-concentration exception, and 8-hour windows for CO/O3.
