# CPCB workbook export metadata checklist

Complete this checklist from the CPCB export itself or documentation that explicitly describes the export used to create these workbooks. Do not infer missing facts from Excel display formatting, timestamp spacing, station location, or a general CPCB instrument protocol.

The Phase-Shift experiment must remain blocked until the three required semantics below have direct evidence.

## Required evidence

| Field | What must be established | Acceptable evidence | Not sufficient |
|---|---|---|---|
| Timestamp timezone | Timezone represented by the workbook timestamps (including whether they are local IST) | CPCB export note/manual, workbook cover note, or written CPCB confirmation explicitly naming the timezone | Bengaluru location, an Excel date serial, or an assumed Asia/Kolkata setting |
| Export cadence and hourly aggregation | Original record cadence and exactly how the workbook's hourly rows were produced (e.g. averaging interval, clock-hour boundaries, handling of partial hours) | CPCB export specification or written confirmation for this report/export | Observed one-hour timestamp spacing alone |
| Pollutant value semantics | Whether each all eight AQI pollutants (PM2.5, PM10, NO2, SO2, CO, O3, NH3 and Pb) cell is a raw hourly concentration, a value derived from shorter interval samples, or an already-running/rolling average; state the window and alignment | CPCB data dictionary/export specification or written confirmation | Column name, number format, chart appearance, or general AQI methodology |

Also record the following when available:

- Units for each pollutant, separately (including the appropriate mass- or volume-based unit).
- Whether timestamps label the start, end, or centre of an averaging interval.
- Missing/invalid instrument values and any sentinel codes.
- Whether values were rounded, corrected, or quality-screened before export.
- Exact workbook filenames, export/report date, and station identity.

## CPCB AQI windows are not raw measurement cadence

CPCB AQI methodology uses pollutant-specific averaging windows to calculate sub-indices (24-hour windows for all eight AQI pollutants (PM2.5, PM10, NO2, SO2, CO, O3, NH3 and Pb) and several other pollutants; 8-hour windows for CO/O3, with the specified O3 exception). That does not by itself establish what a PM value in a particular Excel export represents.

CPCB's CAAQM protocol describes 15-minute average data in its real-time data context. This general protocol fact does not prove that these workbook rows contain 15-minute data, raw hourly averages, or a particular rolling window. Confirm the export's own transformation.

Do not apply another 24-hour rolling mean to a series that is already a running average. Do not treat the AQI averaging window as proof that the workbook stores raw measurements at that cadence.

## Evidence recording procedure

1. Locate the export guide, data dictionary, report notes, or written CPCB clarification for this exact workbook/export.
2. Record the document title, issuing organisation, publication/version date, page or section, and a stable URL or local filename.
3. Quote or paraphrase only the sentence that establishes each field. If the document does not establish a field, leave it unresolved.
4. Record separate evidence for timezone, aggregation and value semantics. One source may support more than one field, but explain which statement supports each.
5. Fill `config/cpcb_export_metadata.json` from the example template, including timestamp interval-label convention and separate evidence for all eight CPCB AQI pollutants. Keep unresolved fields null; do not replace them with guesses.
6. Have the evidence reviewed before setting review status to `verified`. The runner now rejects unreviewed or incomplete metadata and reads the manifest from this JSON file.

## Current project status

The workbook forensic audit can report sheet structure, header labels, nearby unit text, Excel properties, formulas and observed timestamp spacing. It cannot infer timezone or the measurement averaging window. The experiment runner requires a completed evidence-backed JSON record; command-line text assertions are no longer accepted.

Until evidence is recorded and reviewed:

- Do not run the Phase-Shift CPCB experiment.
- Do not claim pollutant units or timestamp timezone are confirmed.
- Do not perform another rolling average.
- Continue to treat the eight workbooks as measured source data with unresolved export semantics.
