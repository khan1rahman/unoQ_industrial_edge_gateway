"""Categorized devices CRUD, live telemetry snapshots, and InfluxDB history."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
import httpx
from pydantic import BaseModel

from app.services.influx_service import query_device_history

router = APIRouter(prefix="/api/devices", tags=["devices"])


class LocationUpdate(BaseModel):
    zone: str
    subzone: str
    location: str


@router.get("")
async def list_devices(request: Request) -> dict:
    db = request.app.state.db
    hub = request.app.state.hub
    devs = db.list_devices()
    snapshot = hub.get_snapshot()

    categorized: dict[str, list[dict]] = {"sensor": [], "relay_module": [], "modbus_rtu": [], "other": []}
    for d in devs:
        d["live_telemetry"] = snapshot.get(d["device_id"], {})
        dtype = d["device_type"]
        if dtype == "relay_module":
            d["channels"] = db.get_relay_channels(d["device_id"], ["relay1", "relay2", "relay3", "relay4"])
            categorized["relay_module"].append(d)
        elif dtype == "modbus_rtu":
            d["channels"] = db.get_relay_channels(d["device_id"], ["coil0", "coil1", "coil2", "coil3"])
            categorized["modbus_rtu"].append(d)
        elif dtype == "sensor":
            categorized["sensor"].append(d)
        else:
            categorized["other"].append(d)

    return {"devices": devs, "categories": categorized}


@router.patch("/{device_id}/location")
async def update_location(device_id: str, body: LocationUpdate, request: Request) -> dict:
    updated = request.app.state.db.update_device_location(device_id, body.zone, body.subzone, body.location)
    if not updated:
        raise HTTPException(status_code=404, detail="device_not_found")
    return {"device": updated}


@router.delete("/{device_id}")
async def revoke_device(device_id: str, request: Request) -> dict:
    gw = request.app.state.settings.gateway_http_url
    async with httpx.AsyncClient(timeout=5.0) as client:
        resp = await client.post(f"{gw}/devices/{device_id}/deny")
        if resp.status_code != 200:
            raise HTTPException(status_code=resp.status_code, detail=resp.text)
        return resp.json()


@router.get("/{device_id}/history")
async def device_history(device_id: str, request: Request, range: str = "-1h") -> dict:
    dev = request.app.state.db.get_device(device_id)
    if not dev:
        raise HTTPException(status_code=404, detail="device_not_found")
    s = request.app.state.settings
    points = await query_device_history(s.influxdb_url, s.influxdb_org, s.influxdb_token, device_id, dev["device_type"], range)
    return {"device_id": device_id, "points": points}
