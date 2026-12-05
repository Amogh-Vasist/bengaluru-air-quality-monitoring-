"""Run offline CPCB station baselines after source semantics are confirmed.

Example:
python scripts/run_phase_shift_baselines.py --source-timezone Asia/Kolkata \
  --hourly-aggregation "documented CPCB hourly aggregation method"
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from cpcb_excel_data import EXPECTED_STATION_FILES, load_cpcb_observations
from data_quality import build_observation_quality_report
from phase_shift_experiments import build_experiment_manifest, evaluate_naive_baselines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-timezone", required=True,
                        help="Timezone explicitly confirmed from CPCB export metadata.")
    parser.add_argument("--hourly-aggregation", required=True,
                        help="Documented export interval/aggregation method.")
    parser.add_argument("--value-semantics", required=True,
                        help="Explicitly state whether values are hourly concentrations or CPCB rolling averages.")
    parser.add_argument("--output-dir", default="artifacts/phase_shift_baselines")
    args = parser.parse_args()

    root = Path(__file__).resolve().parents[1]
    observations, workbook_audit, _ = load_cpcb_observations(root)
    quality = build_observation_quality_report(observations, workbook_audit)

    conflicts = 0
    if not workbook_audit.empty and "Conflicting duplicate groups" in workbook_audit:
        conflicts = int(pd.to_numeric(
            workbook_audit["Conflicting duplicate groups"], errors="coerce"
        ).fillna(0).sum())
    if conflicts:
        raise SystemExit(
            f"Blocked: {conflicts} conflicting duplicate groups need source-workbook review."
        )
    if observations.empty:
        raise SystemExit("Blocked: no CPCB observations were parsed.")
    if quality["Non-hour-aligned timestamps"].fillna(0).astype(int).sum():
        raise SystemExit("Blocked: non-hour-aligned timestamps remain.")
    if quality["Negative values"].fillna(0).astype(int).sum():
        raise SystemExit("Blocked: negative values remain.")

    manifest = build_experiment_manifest(
        source_timezone=args.source_timezone,
        hourly_aggregation=args.hourly_aggregation,
        value_semantics=args.value_semantics,
        input_files=list(EXPECTED_STATION_FILES.values()),
    )
    results = evaluate_naive_baselines(observations)
    output = root / args.output_dir
    output.mkdir(parents=True, exist_ok=True)
    results.to_csv(output / "baseline_metrics.csv", index=False)
    quality.to_csv(output / "data_quality.csv", index=False)
    (output / "experiment_manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    print(results.to_string(index=False))
    print(f"\nSaved reproducible results to {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
