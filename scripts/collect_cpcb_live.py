"""Fetch one CPCB snapshot and archive it to private Supabase storage."""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cpcb_live_data import CPCBLiveClient
from supabase_live_store import SupabaseLiveStore


def main() -> int:
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not url or not key:
        print("Missing SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY secret.", file=sys.stderr)
        return 2

    result = CPCBLiveClient().fetch_bengaluru()
    metrics = result["metrics"]
    returned = int((result["stations"]["Status"] == "Data returned").sum())
    print(
        f"CPCB request hour={result['requested_hour_cpcb']}; "
        f"stations_with_data={returned}/{len(result['stations'])}; "
        f"metric_rows={len(metrics)}"
    )
    if metrics.empty:
        print("CPCB returned no metric rows; nothing was archived.", file=sys.stderr)
        return 1

    saved = SupabaseLiveStore(url, key).save_fetch_result(
        result, capture_source="scheduled"
    )
    print(
        f"Supabase upsert completed: {saved['metric_snapshots']} metric snapshots, "
        f"{saved['chart_points']} chart points."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
