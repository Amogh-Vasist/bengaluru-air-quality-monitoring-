"""Persist CPCB live dashboard responses in a private Supabase project.

Stored values remain source-faithful snapshots. The module deliberately does
not parse CPCB timestamps into UTC or claim that dashboard averages are hourly
training observations; those semantics must be verified separately.
"""
from __future__ import annotations

import math
from typing import Any

import pandas as pd
import requests


class SupabaseLiveStoreError(RuntimeError):
    """Raised when the private CPCB archive cannot be written safely."""


def _clean_number(value: Any):
    if value is None or pd.isna(value):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _clean_text(value: Any):
    if value is None or pd.isna(value):
        return None
    return str(value)


class SupabaseLiveStore:
    """Small PostgREST writer using a server-side service-role credential."""

    def __init__(self, url: str, service_role_key: str, session=None, timeout: int = 30):
        self.url = str(url or "").strip().rstrip("/")
        self.service_role_key = str(service_role_key or "").strip()
        if not self.url or not self.service_role_key:
            raise ValueError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required.")
        if not self.url.startswith("https://"):
            raise ValueError("Supabase URL must use HTTPS.")
        self.session = session or requests.Session()
        self.timeout = timeout

    @property
    def _headers(self):
        return {
            "apikey": self.service_role_key,
            "Authorization": f"Bearer {self.service_role_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Prefer": "resolution=merge-duplicates,return=representation",
        }

    def _upsert(self, table: str, rows: list[dict], conflict: str) -> int:
        if not rows:
            return 0
        try:
            response = self.session.post(
                f"{self.url}/rest/v1/{table}",
                params={"on_conflict": conflict},
                headers=self._headers,
                json=rows,
                timeout=self.timeout,
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            raise SupabaseLiveStoreError(
                f"Supabase write failed for {table}: {type(exc).__name__}"
            ) from exc
        try:
            returned = response.json()
            return len(returned) if isinstance(returned, list) else len(rows)
        except (ValueError, AttributeError):
            return len(rows)

    def save_fetch_result(self, result: dict, capture_source: str = "manual") -> dict:
        """Idempotently upsert current metric snapshots and raw chart points."""
        if capture_source not in {"manual", "scheduled"}:
            raise ValueError("capture_source must be 'manual' or 'scheduled'.")
        requested_hour = str(result.get("requested_hour_cpcb") or "")
        retrieved_at = str(result.get("retrieved_at_utc") or "")
        if not requested_hour or not retrieved_at:
            raise SupabaseLiveStoreError(
                "CPCB result is missing its requested hour or retrieval timestamp."
            )

        metrics = result.get("metrics")
        history = result.get("history")
        if metrics is None or history is None:
            raise SupabaseLiveStoreError("CPCB result is missing metrics/history tables.")

        metric_rows = []
        for row in metrics.to_dict(orient="records"):
            station_id = _clean_text(row.get("Station ID"))
            pollutant = _clean_text(row.get("Pollutant"))
            if not station_id or not pollutant:
                continue
            source_update = _clean_text(row.get("Station last update"))
            source_update_key = source_update or f"requested-hour:{requested_hour}"
            metric_rows.append({
                "station_name": _clean_text(row.get("Station")),
                "station_id": station_id,
                "pollutant": pollutant,
                "unit": _clean_text(row.get("Unit")),
                "average_value": _clean_number(row.get("Average")),
                "minimum_value": _clean_number(row.get("Minimum")),
                "maximum_value": _clean_number(row.get("Maximum")),
                "metric_reported_time": _clean_text(row.get("Metric reported time")),
                "station_last_update_raw": source_update,
                "source_update_key": source_update_key,
                "requested_hour_cpcb": requested_hour,
                "retrieved_at": retrieved_at,
                "capture_source": capture_source,
            })

        unit_by_key = {
            (row["station_id"], row["pollutant"]): row["unit"]
            for row in metric_rows
        }
        history_rows = []
        for row in history.to_dict(orient="records"):
            station_id = _clean_text(row.get("Station ID"))
            pollutant = _clean_text(row.get("Pollutant"))
            source_timestamp = _clean_text(row.get("Timestamp"))
            value = _clean_number(row.get("Value"))
            if not station_id or not pollutant or source_timestamp is None or value is None:
                continue
            history_rows.append({
                "station_name": _clean_text(row.get("Station")),
                "station_id": station_id,
                "pollutant": pollutant,
                "unit": unit_by_key.get((station_id, pollutant)),
                "source_timestamp_raw": source_timestamp,
                "value": value,
                "requested_hour_cpcb": requested_hour,
                "retrieved_at": retrieved_at,
                "capture_source": capture_source,
            })

        metrics_saved = self._upsert(
            "cpcb_live_metric_snapshots",
            metric_rows,
            "station_id,pollutant,source_update_key",
        )
        history_saved = self._upsert(
            "cpcb_live_chart_points",
            history_rows,
            "station_id,pollutant,source_timestamp_raw",
        )
        return {
            "metric_snapshots": metrics_saved,
            "chart_points": history_saved,
        }


def store_from_config(config=None, environ=None):
    """Build a store from Streamlit [supabase] secrets or process environment."""
    import os

    config = config or {}
    environ = os.environ if environ is None else environ
    url = config.get("url") or config.get("SUPABASE_URL") or environ.get("SUPABASE_URL")
    key = (
        config.get("service_role_key")
        or config.get("SUPABASE_SERVICE_ROLE_KEY")
        or environ.get("SUPABASE_SERVICE_ROLE_KEY")
    )
    if not url or not key:
        return None
    return SupabaseLiveStore(url, key)
