"""Smart relay channel naming, manual toggle, and cyclic/acyclic timer config."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
import httpx
from pydantic import BaseModel

router = APIRouter(prefix="/api/relays", tags=["relays"])


class ChannelConfigBody(BaseModel):
    channel_name: str = ""
    timer_mode: str = "none"  # none | cyclic | acyclic
    cyclic_on_min: int = 5
    cyclic_off_min: int = 5
    acyclic_on_hhmm: str = "08:00"
    acyclic_off_hhmm: str = "18:00"
    enabled: bool = False


class RelayCommandBody(BaseModel):
    channel: str
    state: str  # on | off


@router.get("/{device_id}/channels")
async def get_channels(device_id: str, request: Request) -> dict:
    dev = request.app.state.db.get_device(device_id)
    if not dev:
        raise HTTPException(status_code=404, detail="device_not_found")
    keys = ["coil0", "coil1", "coil2", "coil3"] if dev["device_type"] == "modbus_rtu" else ["relay1", "relay2", "relay3", "relay4"]
    return {"channels": request.app.state.db.get_relay_channels(device_id, keys)}


@router.put("/{device_id}/channels/{channel_key}")
async def update_channel_config(device_id: str, channel_key: str, body: ChannelConfigBody, request: Request) -> dict:
    if body.timer_mode not in ("none", "cyclic", "acyclic"):
        raise HTTPException(status_code=400, detail="invalid_timer_mode")
    row = request.app.state.db.upsert_relay_channel(device_id, channel_key, body.model_dump())
    return {"channel": row}


@router.post("/{device_id}/cmd")
async def trigger_relay(device_id: str, body: RelayCommandBody, request: Request) -> dict:
    dev = request.app.state.db.get_device(device_id)
    if not dev:
        raise HTTPException(status_code=404, detail="device_not_found")
    if dev.get("connection_status") != "online":
        raise HTTPException(status_code=409, detail="device_offline")

    state = body.state.strip().lower()
    if state not in ("on", "off"):
        raise HTTPException(status_code=400, detail="state_must_be_on_or_off")
    gw = request.app.state.settings.gateway_http_url
    async with httpx.AsyncClient(timeout=5.0) as client:
        resp = await client.post(f"{gw}/devices/{device_id}/cmd", json={body.channel: state})
        if resp.status_code != 200:
            raise HTTPException(status_code=resp.status_code, detail=resp.text)
        return resp.json()
