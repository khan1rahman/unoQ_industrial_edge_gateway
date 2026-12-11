"""Modbus RTU / PLC / VFD register & coil read/write endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
import httpx
from pydantic import BaseModel

router = APIRouter(prefix="/api/modbus", tags=["modbus"])


class ModbusWriteBody(BaseModel):
    target_type: str  # register | coil
    key: str          # setpoint | reg3 | coil0..coil3
    value: int | str  # 0..65535 for register, on|off for coil


@router.post("/{device_id}/write")
async def write_modbus_target(device_id: str, body: ModbusWriteBody, request: Request) -> dict:
    dev = request.app.state.db.get_device(device_id)
    if not dev:
        raise HTTPException(status_code=404, detail="device_not_found")
    if dev.get("connection_status") != "online":
        raise HTTPException(status_code=409, detail="device_offline")

    gw = request.app.state.settings.gateway_http_url
    payload: dict[str, int | str]
    if body.target_type == "register":
        if body.key not in ("setpoint", "reg3"):
            raise HTTPException(status_code=400, detail="unsupported_register_key")
        payload = {body.key: int(body.value)}
    elif body.target_type == "coil":
        state = str(body.value).strip().lower()
        if state in ("1", "true", "on"):
            state = "on"
        elif state in ("0", "false", "off"):
            state = "off"
        else:
            raise HTTPException(status_code=400, detail="invalid_coil_value")
        payload = {body.key: state}
    else:
        raise HTTPException(status_code=400, detail="invalid_target_type")

    async with httpx.AsyncClient(timeout=5.0) as client:
        resp = await client.post(f"{gw}/devices/{device_id}/cmd", json=payload)
        if resp.status_code != 200:
            raise HTTPException(status_code=resp.status_code, detail=resp.text)
        return resp.json()
