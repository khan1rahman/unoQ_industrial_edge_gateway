"""UNO Q Host OLED Bridge: reads Wi-Fi & Gateway device status and updates STM32 SH1106 OLED
directly via /var/run/arduino-router.sock (MessagePack-RPC, zero external dependencies).
"""

from __future__ import annotations

import json
import os
import socket
import struct
import subprocess
import time
import urllib.error
import urllib.request

ROUTER_SOCKET_PATH = os.getenv("ARDUINO_ROUTER_SOCKET", "/var/run/arduino-router.sock")
GATEWAY_DEVICES_URL = os.getenv("GATEWAY_DEVICES_URL", "")
GATEWAY_PORT = int(os.getenv("GATEWAY_HOST_PORT", "8090"))
POLL_INTERVAL_SEC = float(os.getenv("OLED_POLL_INTERVAL_SEC", "2.0"))
NEW_DEVICE_BANNER_SEC = float(os.getenv("OLED_NEW_DEVICE_BANNER_SEC", "10.0"))
ROTATE_DEVICE_SEC = float(os.getenv("OLED_ROTATE_DEVICE_SEC", "4.0"))

_known_devices: set[str] | None = None
_banner_until: float = 0.0
_banner_device_id: str = ""
_banner_device_type: str = ""
_last_sent_text: str = ""
_last_sent_at: float = 0.0
_device_cycle_idx: int = 0
_last_rotate_at: float = 0.0
_next_msgid: int = 1


def _pack_int(val: int) -> bytes:
    if 0 <= val <= 0x7F:
        return bytes([val])
    if val <= 0xFFFFFFFF:
        return b"\xce" + struct.pack(">I", val)
    raise ValueError(f"Unsupported integer range: {val}")


def _pack_str(text: str) -> bytes:
    raw = text.encode("utf-8")
    n = len(raw)
    if n <= 31:
        return bytes([0xA0 | n]) + raw
    if n <= 0xFF:
        return b"\xd9" + bytes([n]) + raw
    if n <= 0xFFFF:
        return b"\xda" + struct.pack(">H", n) + raw
    raise ValueError(f"String too long for OLED RPC: {n}")


def pack_msgpack_rpc_request(msgid: int, method: str, text_arg: str) -> bytes:
    """Encode MessagePack-RPC Request: [0, msgid, method, [text_arg]]."""
    return (
        b"\x94"  # fixarray of 4 elements
        + _pack_int(0)
        + _pack_int(msgid)
        + _pack_str(method)
        + b"\x91"  # fixarray of 1 element
        + _pack_str(text_arg)
    )


def call_router_bridge(method: str, text_arg: str, timeout_sec: float = 2.0) -> None:
    """Send a MessagePack-RPC request to arduino-router over its Unix domain socket."""
    global _next_msgid
    msgid = _next_msgid
    _next_msgid = (_next_msgid % 0x7FFFFFFF) + 1

    frame = pack_msgpack_rpc_request(msgid, method, text_arg)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout_sec)
        sock.connect(ROUTER_SOCKET_PATH)
        sock.sendall(frame)
        # Read response header/payload (e.g. [1, msgid, nil, nil]) so router completes cleanly
        try:
            sock.recv(1024)
        except TimeoutError:
            pass


def _fit(text: str, width: int = 21) -> str:
    return text[:width]


def get_wifi_ip() -> str | None:
    """Return IPv4 address of wlan0 if up, else None."""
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
                    return token.split("/", 1)[0]
    except Exception:
        pass
    return None


def get_wifi_line(wifi_ip: str | None) -> str:
    """Return concise Wi-Fi status line for the 128px OLED."""
    return _fit(f"WIFI:UP {wifi_ip}") if wifi_ip else "WIFI: DOWN"


def fetch_devices(wifi_ip: str | None) -> tuple[bool, list[dict]]:
    """Fetch authenticated devices from unoq_gateway HTTP API."""
    urls: list[str] = []
    if GATEWAY_DEVICES_URL:
        urls.append(GATEWAY_DEVICES_URL)
    else:
        if wifi_ip:
            urls.append(f"http://{wifi_ip}:{GATEWAY_PORT}/devices")
        urls.append(f"http://127.0.0.1:{GATEWAY_PORT}/devices")

    for url in urls:
        try:
            with urllib.request.urlopen(url, timeout=2.0) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8"))
                    devs = data.get("authenticated_devices", [])
                    return True, devs if isinstance(devs, list) else []
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
            continue
    return False, []


def build_oled_payload() -> str:
    """Build 4 newline-separated lines for the STM32 SH1106 OLED."""
    global _known_devices, _banner_until, _banner_device_id, _banner_device_type
    global _device_cycle_idx, _last_rotate_at

    now = time.monotonic()
    wifi_ip = get_wifi_ip()
    wifi_line = get_wifi_line(wifi_ip)
    gw_ok, devs = fetch_devices(wifi_ip)

    if not gw_ok:
        return "\n".join([wifi_line, "GW: OFFLINE", "Check unoq_gateway", "Port 8090 unreachable"])

    current_ids = {str(d.get("device_id", "")) for d in devs if d.get("device_id")}
    if _known_devices is None:
        _known_devices = set(current_ids)
    else:
        added = sorted(current_ids - _known_devices)
        _known_devices.update(current_ids)
        if added:
            newest_id = added[0]
            newest_dev = next((d for d in devs if d.get("device_id") == newest_id), {})
            _banner_device_id = newest_id
            _banner_device_type = str(newest_dev.get("device_type", "unknown"))
            _banner_until = now + NEW_DEVICE_BANNER_SEC

    if now < _banner_until and _banner_device_id:
        return "\n".join([
            wifi_line,
            "NEW DEVICE ONBOARDED",
            _fit(_banner_device_id),
            _fit(f"TYPE: {_banner_device_type}"),
        ])

    if not devs:
        return "\n".join([wifi_line, "GW: OK | DEV: 0", "No devices onboarded", "Waiting for MQTT..."])

    if now - _last_rotate_at >= ROTATE_DEVICE_SEC:
        _device_cycle_idx = (_device_cycle_idx + 1) % len(devs)
        _last_rotate_at = now
    elif _device_cycle_idx >= len(devs):
        _device_cycle_idx = 0

    dev = devs[_device_cycle_idx]
    dev_id = str(dev.get("device_id", "unknown"))
    conn_status = str(dev.get("connection_status", "unknown")).upper()
    online_count = sum(1 for d in devs if str(d.get("connection_status", "")).lower() == "online")

    return "\n".join([
        wifi_line,
        _fit(f"DEV:{len(devs)} ON:{online_count}"),
        _fit(dev_id),
        _fit(f"STATUS: {conn_status}"),
    ])


def main() -> int:
    global _last_sent_text, _last_sent_at
    print(f"[oled_bridge] Starting (socket={ROUTER_SOCKET_PATH}, gateway={GATEWAY_DEVICES_URL})")
    while True:
        text = build_oled_payload()
        now = time.monotonic()
        if text != _last_sent_text or (now - _last_sent_at) >= 10.0:
            try:
                call_router_bridge("update_oled", text)
                _last_sent_text = text
                _last_sent_at = now
            except Exception as exc:
                print(f"[oled_bridge] Router RPC failed: {exc}")
        time.sleep(POLL_INTERVAL_SEC)


if __name__ == "__main__":
    raise SystemExit(main())
