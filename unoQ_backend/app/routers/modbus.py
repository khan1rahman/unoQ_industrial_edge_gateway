"""Modbus RTU / PLC / VFD register & coil read/write and watchlist endpoints."""

from __future__ import annotations

import asyncio
import time
import uuid

from fastapi import APIRouter, HTTPException, Request
import httpx
from pydantic import BaseModel

router = APIRouter(prefix="/api/modbus", tags=["modbus"])


class ModbusWriteBody(BaseModel):
    target_type: str  # register | coil
    key: str          # setpoint | reg3 | coil0..coil3
    value: int | str  # 0..65535 for register, on|off for coil


class ModbusRwBody(BaseModel):
    op: str           # read_holding | read_input | read_coils | write_reg | write_coil
    addr: int         # 0..65535
    count: int = 1    # 1..16 (for reads)
    value: int = 0    # 0..65535 (for writes)


class WatchlistRegisterBody(BaseModel):
    reg_type: str     # holding | input | coil
    addr: int         # 0..65535
    label: str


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


@router.post("/{device_id}/rw")
async def modbus_read_write(device_id: str, body: ModbusRwBody, request: Request) -> dict:
    db = request.app.state.db
    dev = db.get_device(device_id)
    if not dev:
        raise HTTPException(status_code=404, detail="device_not_found")
    if dev.get("connection_status") != "online":
        raise HTTPException(status_code=409, detail="device_offline")

    req_id = uuid.uuid4().hex
    cmd_payload: dict[str, int | str] = {
        "request_id": req_id,
        "op": body.op,
        "addr": body.addr,
    }
    if body.op in ("read_holding", "read_input", "read_coils"):
        cmd_payload["count"] = body.count
    else:
        cmd_payload["value"] = body.value

    gw = request.app.state.settings.gateway_http_url
    async with httpx.AsyncClient(timeout=5.0) as client:
        resp = await client.post(f"{gw}/devices/{device_id}/cmd", json=cmd_payload)
        if resp.status_code != 200:
            raise HTTPException(status_code=resp.status_code, detail=resp.text)

        deadline = time.monotonic() + 4.0
        while time.monotonic() < deadline:
            r2 = await client.get(f"{gw}/modbus/rpc_result/{req_id}")
            if r2.status_code == 200:
                result = r2.json()
                if result.get("ok"):
                    reg_type = "coil" if "coil" in body.op else ("input" if "input" in body.op else "holding")
                    vals = result.get("values", [])
                    if body.op in ("write_reg", "write_coil"):
                        db.upsert_modbus_register(device_id, reg_type, body.addr, "", int(body.value))
                    elif isinstance(vals, list) and vals:
                        for offset, val in enumerate(vals):
                            existing = [x for x in db.list_modbus_registers(device_id) if x["reg_type"] == reg_type and x["addr"] == body.addr + offset]
                            if existing:
                                db.upsert_modbus_register(device_id, reg_type, body.addr + offset, "", int(val))
                return result
            await asyncio.sleep(0.15)

    raise HTTPException(status_code=504, detail="modbus_rpc_timeout")


@router.get("/{device_id}/registers")
async def list_registers(device_id: str, request: Request) -> dict:
    return {"registers": request.app.state.db.list_modbus_registers(device_id)}


@router.put("/{device_id}/registers")
async def save_register(device_id: str, body: WatchlistRegisterBody, request: Request) -> dict:
    if body.reg_type not in ("holding", "input", "coil"):
        raise HTTPException(status_code=400, detail="invalid_reg_type")
    if body.addr < 0 or body.addr > 65535:
        raise HTTPException(status_code=400, detail="invalid_addr")
    row = request.app.state.db.upsert_modbus_register(device_id, body.reg_type, body.addr, body.label)
    return {"register": row}


@router.delete("/{device_id}/registers/{reg_type}/{addr}")
async def delete_register(device_id: str, reg_type: str, addr: int, request: Request) -> dict:
    ok = request.app.state.db.delete_modbus_register(device_id, reg_type, addr)
    if not ok:
        raise HTTPException(status_code=404, detail="register_not_found")
    return {"status": "deleted"}
