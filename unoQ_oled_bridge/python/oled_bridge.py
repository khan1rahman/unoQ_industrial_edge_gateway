"""UNO Q Host OLED Bridge: reads Wi-Fi & Gateway device status and updates STM32 SH1106 OLED."""

from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.error
import urllib.request

from arduino.app_utils import App, Bridge

GATEWAY_DEVICES_URL = os.getenv("GATEWAY_DEVICES_URL", "http://127.0.0.1:8090/devices")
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


def _fit(text: str, width: int = 21) -> str:
    return text[:width]


def get_wifi_line() -> str:
    """Return concise Wi-Fi status line for the 128px OLED."""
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
                    ip_addr = token.split("/", 1)[0]
                    return _fit(f"WIFI:UP {ip_addr}")
    except Exception:
        pass
    return "WIFI: DOWN"


def fetch_devices() -> tuple[bool, list[dict]]:
    """Fetch authenticated devices from unoq_gateway HTTP API."""
    try:
        with urllib.request.urlopen(GATEWAY_DEVICES_URL, timeout=2.0) as resp:
            if resp.status != 200:
                return False, []
            data = json.loads(resp.read().decode("utf-8"))
            devs = data.get("authenticated_devices", [])
            return True, devs if isinstance(devs, list) else []
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        return False, []


def build_oled_payload() -> str:
    """Build 4 newline-separated lines for the STM32 SH1106 OLED."""
    global _known_devices, _banner_until, _banner_device_id, _banner_device_type
    global _device_cycle_idx, _last_rotate_at

    now = time.monotonic()
    wifi_line = get_wifi_line()
    gw_ok, devs = fetch_devices()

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


def loop() -> None:
    global _last_sent_text, _last_sent_at

    text = build_oled_payload()
    now = time.monotonic()
    if text != _last_sent_text or (now - _last_sent_at) >= 10.0:
        try:
            Bridge.call("update_oled", text)
            _last_sent_text = text
            _last_sent_at = now
        except Exception as exc:
            print(f"[oled_bridge] Bridge.call failed: {exc}")

    time.sleep(POLL_INTERVAL_SEC)


if __name__ == "__main__":
    App.run(user_loop=loop)
