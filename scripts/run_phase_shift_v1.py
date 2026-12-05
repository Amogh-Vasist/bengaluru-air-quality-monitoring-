"""Run the six-station Phase-Shift V1 offline evaluation on CPCB workbooks.

This command creates evaluation artifacts only. It does not publish live
forecasts or train on synthetic observations.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import pandas as pd

from cpcb_excel_data import EXPECTED_STATION_FILES, load_cpcb_observations
from cpcb_export_metadata import CPCBMetadataError, load_verified_cpcb_metadata
from data_quality import build_observation_quality_report
from phase_shift_network import SPATIAL_STATION_NAMES
from phase_shift_experiments import build_experiment_manifest
from phase_shift_trainer import evaluate_phase_shift_v1


def parse_horizons(value: str) -> tuple[int, ...]:
    """Parse comma-separated positive whole-hour horizons."""
    try:
        horizons = tuple(int(part.strip()) for part in value.split(","))
    except (TypeError, ValueError) as exc:
        raise argparse.ArgumentTypeError(
            "Horizons must be comma-separated positive integers, e.g. 1,6,24."
        ) from exc
    if not horizons or any(horizon <= 0 for horizon in horizons):
        raise argparse.ArgumentTypeError("Horizons must be positive whole hours.")
    if len(set(horizons)) != len(horizons):
        raise argparse.ArgumentTypeError("Horizons must not contain duplicates.")
    return horizons


def validate_cpcb_inputs(
    observations: pd.DataFrame,
    workbook_audit: pd.DataFrame,
    quality: pd.DataFrame,
) -> list[str]:
    """Return blocking data-quality issues; never repair or impute readings."""
    issues = []
    if observations.empty:
        return ["No CPCB observations were parsed."]

    present = set(observations["station"].dropna().astype(str))
    missing_stations = sorted(set(SPATIAL_STATION_NAMES) - present)
    if missing_stations:
        issues.append(
            "Missing spatial-network stations: " + ", ".join(missing_stations)
        )

    if not workbook_audit.empty:
        if "Conflicting duplicate groups" in workbook_audit:
            count = int(pd.to_numeric(
                workbook_audit["Conflicting duplicate groups"], errors="coerce"
            ).fillna(0).sum())
            if count:
                issues.append(f"{count} conflicting duplicate groups need source review.")

        # The parser excludes invalid/non-numeric/negative rows from its
        # observation frame. Preserve those source-workbook diagnostics as gates.
        detail_text = " ".join(
            workbook_audit.get("Details", pd.Series(dtype=str)).dropna().astype(str)
        )
        diagnostic_counts = {
            label: sum(int(value) for value in re.findall(
                rf"{label}=(\d+)", detail_text
            ))
            for label in ("invalid timestamps", "non-numeric", "negative")
        }
        for label, count in diagnostic_counts.items():
            if count:
                issues.append(
                    f"{count} source-workbook {label} entries require review."
                )

    if not quality.empty:
        for column, label in (
            ("Non-hour-aligned timestamps", "non-hour-aligned timestamps"),
            ("Negative values", "negative values"),
            ("Conflicting duplicate timestamps", "conflicting duplicate timestamps"),
            ("Values > 1000 (source units; review)", "extreme values (>1000; manual review)"),
        ):
            if column in quality:
                count = int(pd.to_numeric(
                    quality[column], errors="coerce"
                ).fillna(0).sum())
                if count:
                    issues.append(f"{count} {label} found.")

        if "Invalid rows in supplied frame" in quality:
            count = int(pd.to_numeric(
                quality["Invalid rows in supplied frame"], errors="coerce"
            ).fillna(0).sum())
            if count:
                issues.append(f"{count} invalid observation rows found.")

    return issues


def save_evaluation_artifacts(result: dict, quality: pd.DataFrame, output_dir: Path) -> None:
    """Write reproducible offline evaluation outputs, not live predictions."""
    output_dir.mkdir(parents=True, exist_ok=True)
    result["metrics"].to_csv(output_dir / "phase_shift_metrics.csv", index=False)
    result.get("fold_summary", pd.DataFrame()).to_csv(
        output_dir / "phase_shift_fold_summary.csv", index=False
    )
    quality.to_csv(output_dir / "data_quality.csv", index=False)
    diagnostics = {
        "status": result["status"],
        "training_end": result["training_end"].isoformat(),
        "test_start": result["test_start"].isoformat(),
        "models": result["models"],
        "folds": result.get("folds", []),
        "note": "Offline held-out evaluation only; not a live forecasting artifact.",
    }
    (output_dir / "model_diagnostics.json").write_text(
        json.dumps(diagnostics, indent=2, allow_nan=False), encoding="utf-8"
    )
    (output_dir / "experiment_manifest.json").write_text(
        json.dumps(result["manifest"], indent=2, allow_nan=False), encoding="utf-8"
    )


def main(argv=None, *, project_root: Path | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--metadata-file", default="config/cpcb_export_metadata.json",
        help=(
            "Reviewed CPCB export metadata JSON with source-document evidence. "
            "Start from config/cpcb_export_metadata.example.json."
        ),
    )
    parser.add_argument("--horizons", type=parse_horizons, default=(1, 6, 24))
    parser.add_argument("--test-fraction", type=float, default=0.2)
    parser.add_argument("--fold-count", type=int, default=3)
    parser.add_argument("--min-train-timestamps", type=int, default=72)
    parser.add_argument("--max-lag-hours", type=int, default=6)
    parser.add_argument("--min-lag-pairs", type=int, default=24)
    parser.add_argument("--min-fit-rows", type=int, default=24)
    parser.add_argument("--ridge-alpha", type=float, default=10.0)
    parser.add_argument("--max-total-abs-weight", type=float, default=0.6)
    parser.add_argument(
        "--output-dir", default="artifacts/phase_shift_v1",
        help="Output directory, relative to repository root unless absolute.",
    )
    args = parser.parse_args(argv)

    root = Path(project_root) if project_root is not None else Path(__file__).resolve().parents[1]
    metadata_path = Path(args.metadata_file)
    if not metadata_path.is_absolute():
        metadata_path = root / metadata_path
    try:
        verified_metadata = load_verified_cpcb_metadata(metadata_path)
    except CPCBMetadataError as exc:
        parser.error(f"CPCB export metadata gate blocked evaluation: {exc}")

    expected_workbooks = set(EXPECTED_STATION_FILES.values())
    supplied_workbooks = set(verified_metadata["input_files"])
    if supplied_workbooks != expected_workbooks:
        missing = sorted(expected_workbooks - supplied_workbooks)
        unexpected = sorted(supplied_workbooks - expected_workbooks)
        parser.error(
            "CPCB metadata workbook list must match all eight repository workbooks. "
            f"Missing: {missing}; unexpected: {unexpected}."
        )
    observations, workbook_audit, _ = load_cpcb_observations(root)
    quality = build_observation_quality_report(observations, workbook_audit)
    issues = validate_cpcb_inputs(observations, workbook_audit, quality)
    if issues:
        parser.error("CPCB data-quality gates blocked evaluation: " + " ".join(issues))

    manifest = build_experiment_manifest(
        source_timezone=verified_metadata["source_timezone"],
        hourly_aggregation=verified_metadata["hourly_aggregation"],
        value_semantics=verified_metadata["value_semantics"],
        input_files=[
            EXPECTED_STATION_FILES[name] for name in SPATIAL_STATION_NAMES
        ],
    )
    manifest["metadata_evidence"] = verified_metadata["metadata_evidence"]
    manifest["metadata_evidence"]["workbooks"] = verified_metadata["input_files"]
    result = evaluate_phase_shift_v1(
        observations,
        manifest=manifest,
        horizons=args.horizons,
        test_fraction=args.test_fraction,
        fold_count=args.fold_count,
        min_train_timestamps=args.min_train_timestamps,
        max_lag_hours=args.max_lag_hours,
        min_lag_pairs=args.min_lag_pairs,
        min_fit_rows=args.min_fit_rows,
        alpha=args.ridge_alpha,
        max_total_abs_weight=args.max_total_abs_weight,
    )
    if result["metrics"].empty:
        parser.error(
            "Phase-Shift evaluation produced no eligible forecast comparisons; "
            "inspect coverage and exact historical references."
        )

    output = Path(args.output_dir)
    if not output.is_absolute():
        output = root / output
    save_evaluation_artifacts(result, quality, output)
    print(result["metrics"].to_string(index=False))
    print(f"\nSaved offline evaluation artifacts to: {output}")
    print("No live forecast has been published.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
