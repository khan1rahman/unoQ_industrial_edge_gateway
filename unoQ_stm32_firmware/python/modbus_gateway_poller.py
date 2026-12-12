"""UNO Q Host Modbus Gateway Poller:
Polls STM32 Modbus RTU slave(s) via /var/run/arduino-router.sock, forwards telemetry/LWT
to unoq_gateway (:8090 -> MQTT -> Node-RED -> InfluxDB & OLED), and executes queued
downlink coil/setpoint commands.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from typing import Any

from modbus_bridge import call_modbus

SLAVE_ID = int(os.getenv("MODBUS_SLAVE_ID", "1"))
GATEWAY_PORT = int(os.getenv("GATEWAY_HOST_PORT", "8090"))
POLL_INTERVAL_SEC = float(os.getenv("MODBUS_POLL_INTERVAL_SEC", "5.0"))
CMD_CHECK_INTERVAL_SEC = float(os.getenv("MODBUS_CMD_CHECK_INTERVAL_SEC", "0.35"))


def get_gateway_base_urls() -> list[str]:
    explicit = os.getenv("GATEWAY_BASE_URL", "").strip().rstrip("/")
    if explicit:
        return [explicit]
    urls: list[str] = []
    try:
        res = subprocess.run(
            ["ip", "-4", "-o", "addr", "show", "wlan0"],
            capture_output=True,
            text=True,
            timeout=2,
        )
        if res.returncode == 0 and res.stdout.strip():
            for token in res.stdout.split():
                if "/" in token and token.count(".") == 3:
                    urls.append(f"http://{token.split('/', 1)[0]}:{GATEWAY_PORT}")
                    break
    except Exception:
        pass
    urls.append(f"http://127.0.0.1:{GATEWAY_PORT}")
    return urls


def _http_json(method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any] | None:
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    for base in get_gateway_base_urls():
        req = urllib.request.Request(f"{base}{path}", data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=2.5) as resp:
                if resp.status == 200:
                    return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
            continue
    return None


def _parse_ok_ints(resp: str, expected_len: int) -> list[int] | None:
    parts = resp.split(",")
    if not parts or parts[0] != "OK" or len(parts) - 1 != expected_len:
        return None
    try:
        return [int(x) for x in parts[1:]]
    except ValueError:
        return None


def poll_slave_once(slave_id: int) -> tuple[bool, dict[str, Any] | None, str]:
    holding_raw = call_modbus(f"read_holding,{slave_id},0,4")
    holding = _parse_ok_ints(holding_raw, 4)
    if holding is None:
        return False, None, holding_raw

    input_raw = call_modbus(f"read_input,{slave_id},0,2")
    inputs = _parse_ok_ints(input_raw, 2) or [0, 0]

    coils_raw = call_modbus(f"read_coils,{slave_id},0,4")
    coils = _parse_ok_ints(coils_raw, 4) or [0, 0, 0, 0]

    telemetry: dict[str, Any] = {
        "timestamp": int(time.time()),
        "temperature": round(holding[0] / 10.0, 2),
        "humidity": round(holding[1] / 10.0, 2),
        "distance": holding[2],
        "setpoint": holding[3],
        "uptime_sec": inputs[0],
        "status_word": inputs[1],
        "coils": coils,
    }
    for idx, bit in enumerate(coils):
        telemetry[f"coil_{idx}"] = bit
    return True, telemetry, ""


def execute_pending_commands() -> bool:
    """Fetch and execute any queued downlink commands. Returns True if at least one executed."""
    res = _http_json("GET", "/modbus/commands")
    if not res:
        return False
    cmds = res.get("commands", [])
    if not isinstance(cmds, list) or not cmds:
        return False

    executed = False
    for item in cmds:
        slave_id = int(item.get("slave_id", SLAVE_ID))
        req_id = item.get("request_id")
        cmd = item.get("command", {})
        if not isinstance(cmd, dict):
            continue

        op = cmd.get("op")
        if op:
            addr = int(cmd.get("addr", 0))
            arg2 = int(cmd.get("count", 1)) if op in ("read_holding", "read_input", "read_coils") else int(cmd.get("value", 0))
            out = call_modbus(f"{op},{slave_id},{addr},{arg2}")
            print(f"[modbus_poller] {op} slave={slave_id} addr={addr} arg={arg2} -> {out}")
            if op in ("write_reg", "write_coil"):
                executed = True
            if req_id:
                parts = out.split(",")
                ok = bool(parts and parts[0] == "OK")
                values = [int(x) for x in parts[1:]] if ok and len(parts) > 1 else []
                _http_json(
                    "POST",
                    "/modbus/rpc_result",
                    {"request_id": req_id, "ok": ok, "op": op, "addr": addr, "values": values, "raw": out},
                )
            continue

        for key, val in cmd.items():
            if key.startswith("coil"):
                idx = int(key[4:])
                state = 1 if str(val).lower() == "on" else 0
                out = call_modbus(f"write_coil,{slave_id},{idx},{state}")
                print(f"[modbus_poller] write_coil slave={slave_id} coil={idx} state={state} -> {out}")
                executed = True
            elif key in ("setpoint", "reg3"):
                out = call_modbus(f"write_reg,{slave_id},3,{int(val)}")
                print(f"[modbus_poller] write_reg slave={slave_id} reg=3 val={int(val)} -> {out}")
                executed = True
    return executed


def main() -> int:
    print(f"[modbus_poller] Starting (slave_id={SLAVE_ID}, poll={POLL_INTERVAL_SEC}s)")
    last_poll = 0.0
    while True:
        try:
            cmd_ran = execute_pending_commands()
            now = time.monotonic()
            if cmd_ran or (now - last_poll) >= POLL_INTERVAL_SEC:
                ok, telemetry, err = poll_slave_once(SLAVE_ID)
                _http_json(
                    "POST",
                    "/modbus/telemetry",
                    {"slave_id": SLAVE_ID, "ok": ok, "telemetry": telemetry, "error": err},
                )
                last_poll = time.monotonic()
        except Exception as exc:
            print(f"[modbus_poller] Loop error: {exc}")
        time.sleep(CMD_CHECK_INTERVAL_SEC)


if __name__ == "__main__":
    raise SystemExit(main())
