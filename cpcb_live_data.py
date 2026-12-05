"""Read latest public station metrics from CPCB's live AQI dashboard.

The CPCB dashboard endpoints used here are public, browser-facing endpoints.
They are not a versioned public API contract; response-shape checks therefore
fail closed and preserve per-station errors rather than inventing readings.
"""
from __future__ import annotations

import base64
import json
from datetime import datetime, timezone
from typing import Any

import pandas as pd
import requests

from station_metadata import STATION_REGISTRY

CPCB_LIVE_PARAMETERS_URL = (
    "https://airquality.cpcb.gov.in/aqi_dashboard/aqi_all_Parameters"
)
CPCB_LIVE_HEADERS = {
    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    "Accept": "q=0.8;application/json;q=0.9",
}
CPCB_LIVE_COOKIES = {"ccr_public": "A"}
REQUEST_TIMEOUT_SECONDS = 25


class CPCBLiveDataError(RuntimeError):
    """Raised when the CPCB live response cannot be safely interpreted."""


def _decode_cpcb_response(content: bytes) -> dict[str, Any]:
    """Decode the dashboard's base64 JSON response (or plain JSON if returned)."""
    if not content:
        raise CPCBLiveDataError("CPCB returned an empty response.")
    raw = content.strip()
    if raw.startswith(b"{") or raw.startswith(b"["):
        decoded = raw
    else:
        try:
            decoded = base64.b64decode(raw, validate=True)
        except (ValueError, base64.binascii.Error) as exc:
            raise CPCBLiveDataError("CPCB response was neither JSON nor valid base64 JSON.") from exc
    try:
        parsed = json.loads(decoded.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CPCBLiveDataError("CPCB response did not contain valid UTF-8 JSON.") from exc
    if not isinstance(parsed, dict):
        raise CPCBLiveDataError("CPCB response JSON must be an object.")
    return parsed


def _number_or_none(value):
    if value is None:
        return None
    if isinstance(value, str) and value.strip().lower() in {"", "-", "na", "n/a", "null"}:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if pd.isna(number):
        return None
    return number


def _cpcb_hour_string(as_of=None) -> str:
    """Format the current India-local hour in CPCB dashboard's Z-suffixed form.

    The dashboard's legacy endpoint expects the India wall-clock hour, even
    though its request field is conventionally suffixed with 'Z'. Converting
    the timestamp to UTC shifts the requested hour by 5h30 and can query a
    stale/nonexistent slot.
    """
    now = pd.Timestamp(as_of) if as_of is not None else pd.Timestamp.now(tz="Asia/Kolkata")
    if now.tzinfo is None:
        raise ValueError("as_of must be timezone-aware.")
    now = now.tz_convert("Asia/Kolkata").floor("h")
    return now.strftime("%Y-%m-%dT%H:00:00Z")


def _normalize_station_response(station_name: str, station_id: str, payload: dict):
    metrics = payload.get("metrics")
    if not isinstance(metrics, list):
        raise CPCBLiveDataError("CPCB station response did not contain a metrics list.")

    update_time = payload.get("lastUpdate") or payload.get("last_updated")
    metric_rows = []
    for metric in metrics:
        if not isinstance(metric, dict):
            continue
        pollutant = metric.get("name") or metric.get("parameter") or metric.get("pollutant")
        if not pollutant:
            continue
        metric_rows.append({
            "Station": station_name,
            "Station ID": station_id,
            "Pollutant": str(pollutant),
            "Unit": metric.get("unit") or metric.get("unitName") or metric.get("units"),
            "Average": _number_or_none(metric.get("avg", metric.get("average"))),
            "Minimum": _number_or_none(metric.get("min", metric.get("minimum"))),
            "Maximum": _number_or_none(metric.get("max", metric.get("maximum"))),
            "Metric reported time": metric.get("avgDesc"),
            "Station last update": update_time,
        })

    chart_data = payload.get("chartData")
    history_rows = []
    if isinstance(chart_data, list):
        for index, series in enumerate(chart_data):
            if not isinstance(series, list) or len(series) < 2:
                continue
            metric_name = (
                str(metrics[index].get("name", f"Series {index + 1}"))
                if index < len(metrics) and isinstance(metrics[index], dict)
                else f"Series {index + 1}"
            )
            for point in series[1:]:
                if not isinstance(point, (list, tuple)) or len(point) < 2:
                    continue
                value = _number_or_none(point[1])
                if point[0] is None or value is None:
                    continue
                history_rows.append({
                    "Station": station_name,
                    "Station ID": station_id,
                    "Pollutant": metric_name,
                    "Timestamp": point[0],
                    "Value": value,
                })

    if not metric_rows:
        raise CPCBLiveDataError("CPCB returned no usable pollutant metric rows.")
    return metric_rows, history_rows, update_time


class CPCBLiveClient:
    """Small client for CPCB's public station-parameter dashboard endpoint."""

    def __init__(self, session=None, timeout: int = REQUEST_TIMEOUT_SECONDS):
        self.session = session or requests.Session()
        self.timeout = timeout

    def fetch_station(self, station_id: str, as_of=None) -> dict[str, Any]:
        if not isinstance(station_id, str) or not station_id.startswith("site_"):
            raise ValueError("A CPCB station ID such as site_162 is required.")
        date_time = _cpcb_hour_string(as_of)
        body = base64.b64encode(json.dumps(
            {"station_id": station_id, "date": date_time},
            separators=(",", ":"),
        ).encode("utf-8")).decode("ascii")
        request_args = {
            "headers": CPCB_LIVE_HEADERS,
            "cookies": CPCB_LIVE_COOKIES,
            "data": body,
            "timeout": self.timeout,
        }
        try:
            response = self.session.post(
                CPCB_LIVE_PARAMETERS_URL, verify=True, **request_args
            )
        except requests.exceptions.SSLError:
            # Some CPCB deployments have intermittently served incomplete
            # certificate chains. Retry insecurely only for this TLS failure;
            # normal requests always retain certificate verification.
            response = self.session.post(
                CPCB_LIVE_PARAMETERS_URL, verify=False, **request_args
            )
        response.raise_for_status()
        return _decode_cpcb_response(response.content)

    def fetch_bengaluru(self, as_of=None) -> dict[str, Any]:
        """Fetch each configured Bengaluru station independently."""
        requested_hour = _cpcb_hour_string(as_of)
        metric_rows, history_rows, station_rows = [], [], []
        for station_name, metadata in STATION_REGISTRY.items():
            station_id = metadata.get("official_station_id")
            if not station_id:
                station_rows.append({
                    "Station": station_name, "Station ID": None,
                    "Status": "Blocked: station ID not configured",
                    "Last update": None, "Details": "No verified CPCB station ID",
                })
                continue
            try:
                payload = self.fetch_station(station_id, as_of=as_of)
                station_metrics, station_history, update_time = _normalize_station_response(
                    station_name, station_id, payload
                )
                metric_rows.extend(station_metrics)
                history_rows.extend(station_history)
                station_rows.append({
                    "Station": station_name, "Station ID": station_id,
                    "Status": "Data returned",
                    "Last update": update_time,
                    "Details": f"{len(station_metrics)} pollutant metrics returned",
                })
            except (requests.RequestException, CPCBLiveDataError, ValueError) as exc:
                station_rows.append({
                    "Station": station_name, "Station ID": station_id,
                    "Status": "Unavailable",
                    "Last update": None,
                    "Details": f"{type(exc).__name__}: {exc}",
                })

        return {
            "requested_hour_cpcb": requested_hour,
            "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
            "metrics": pd.DataFrame(metric_rows, columns=[
                "Station", "Station ID", "Pollutant", "Unit", "Average", "Minimum",
                "Maximum", "Metric reported time", "Station last update",
            ]),
            "history": pd.DataFrame(history_rows, columns=[
                "Station", "Station ID", "Pollutant", "Timestamp", "Value",
            ]),
            "stations": pd.DataFrame(station_rows, columns=[
                "Station", "Station ID", "Status", "Last update", "Details",
            ]),
        }
