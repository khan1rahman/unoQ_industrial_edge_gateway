"""InfluxDB v2 Flux query helper for historical telemetry charts."""

from __future__ import annotations

import csv
import io
from typing import Any

import httpx


BUCKET_BY_TYPE = {
    "sensor": "telemetry_sensor",
    "relay_module": "telemetry_relay",
    "4ch_relay_module": "telemetry_relay",
    "modbus_rtu": "telemetry_modbus",
}


async def query_device_history(
    influx_url: str,
    org: str,
    token: str,
    device_id: str,
    device_type: str,
    range_str: str = "-1h",
) -> list[dict[str, Any]]:
    """Query recent time-series points for a device from its device-type InfluxDB bucket."""
    bucket = BUCKET_BY_TYPE.get(device_type, "telemetry_raw")
    flux = (
        f'from(bucket: "{bucket}") '
        f'|> range(start: {range_str}) '
        f'|> filter(fn: (r) => r["device_id"] == "{device_id}") '
        f'|> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value") '
        f'|> sort(columns: ["_time"], desc: false) '
        f'|> limit(n: 200)'
    )
    async with httpx.AsyncClient(timeout=5.0) as client:
        resp = await client.post(
            f"{influx_url}/api/v2/query",
            params={"org": org},
            headers={
                "Authorization": f"Token {token}",
                "Accept": "application/csv",
                "Content-Type": "application/vnd.flux",
            },
            content=flux,
        )
        if resp.status_code != 200:
            return []

    points: list[dict[str, Any]] = []
    reader = csv.reader(io.StringIO(resp.text))
    headers: list[str] | None = None
    skip_cols = {"", "result", "table", "_start", "_stop", "_measurement", "device_id", "device_type", "zone", "subzone", "location", "quality"}
    for row in reader:
        if not row or row[0].startswith("#"):
            continue
        if headers is None:
            headers = row
            continue
        if row == headers:
            continue
        item: dict[str, Any] = {}
        for idx, col in enumerate(headers):
            if idx >= len(row) or col in skip_cols:
                continue
            val = row[idx]
            if col == "_time":
                item["time"] = val
            else:
                try:
                    item[col] = float(val) if "." in val else int(val)
                except ValueError:
                    item[col] = val
        if item:
            points.append(item)
    return points
