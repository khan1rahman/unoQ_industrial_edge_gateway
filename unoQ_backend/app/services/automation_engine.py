"""Background automation engine for cyclic/acyclic relay timers and sensor-threshold rules."""

from __future__ import annotations

import asyncio
from datetime import datetime
import logging
import time
from typing import Any

import httpx

from app.db import BackendDatabase
from app.services.mqtt_live import LiveMqttHub

logger = logging.getLogger("unoq_backend.automation")


def _compare(val: float, op: str, threshold: float) -> bool:
    if op == ">":
        return val > threshold
    if op == ">=":
        return val >= threshold
    if op == "<":
        return val < threshold
    if op == "<=":
        return val <= threshold
    if op == "==":
        return val == threshold
    return False


class AutomationEngine:
    """Evaluates relay_channels timers and relay_automation rules periodically."""

    def __init__(self, db: BackendDatabase, hub: LiveMqttHub, gateway_http_url: str) -> None:
        self.db = db
        self.hub = hub
        self.gateway_http_url = gateway_http_url
        self._task: asyncio.Task[None] | None = None
        self._stop = False
        self._cyclic_anchor: dict[tuple[str, str], float] = {}
        self._last_rule_action: dict[int, bool] = {}

    def start(self) -> None:
        self._stop = False
        self._task = asyncio.create_task(self._run_loop())

    async def stop(self) -> None:
        self._stop = True
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _send_cmd(self, device_id: str, channel_key: str, action: str) -> None:
        async with httpx.AsyncClient(timeout=3.0) as client:
            try:
                resp = await client.post(
                    f"{self.gateway_http_url}/devices/{device_id}/cmd",
                    json={channel_key: action},
                )
                if resp.status_code == 200:
                    self.db.mark_channel_state(device_id, channel_key, action)
            except Exception as exc:
                logger.warning("Automation cmd dispatch failed (%s %s=%s): %s", device_id, channel_key, action, exc)

    async def _evaluate_timers(self) -> None:
        now_mono = time.monotonic()
        now_hhmm = datetime.now().strftime("%H:%M")

        for ch in self.db.list_all_timer_channels():
            key = (ch["device_id"], ch["channel_key"])
            mode = ch["timer_mode"]
            desired: str | None = None

            if mode == "cyclic":
                on_sec = max(60, int(ch["cyclic_on_min"]) * 60)
                off_sec = max(60, int(ch["cyclic_off_min"]) * 60)
                period = on_sec + off_sec
                anchor = self._cyclic_anchor.setdefault(key, now_mono)
                elapsed = (now_mono - anchor) % period
                desired = "on" if elapsed < on_sec else "off"
            elif mode == "acyclic":
                on_t = str(ch["acyclic_on_hhmm"])
                off_t = str(ch["acyclic_off_hhmm"])
                if on_t <= off_t:
                    in_window = on_t <= now_hhmm < off_t
                else:
                    in_window = now_hhmm >= on_t or now_hhmm < off_t
                desired = "on" if in_window else "off"

            if desired and desired != ch.get("last_state"):
                await self._send_cmd(ch["device_id"], ch["channel_key"], desired)

    async def _evaluate_rules(self) -> None:
        snapshot = self.hub.get_snapshot()
        for rule in self.db.list_automation_rules(enabled_only=True):
            tel = snapshot.get(rule["trigger_device_id"])
            if not tel:
                continue
            raw_val = tel.get(rule["trigger_metric"])
            if raw_val is None or isinstance(raw_val, bool):
                continue
            try:
                val = float(raw_val)
            except (TypeError, ValueError):
                continue

            matched = _compare(val, rule["operator"], float(rule["threshold"]))
            rule_id = int(rule["rule_id"])
            prev = self._last_rule_action.get(rule_id)
            if matched and prev is not True:
                await self._send_cmd(rule["target_device_id"], rule["target_channel"], rule["action"])
                self.db.mark_rule_triggered(rule_id)
            self._last_rule_action[rule_id] = matched

    async def _run_loop(self) -> None:
        while not self._stop:
            try:
                await self._evaluate_timers()
                await self._evaluate_rules()
            except Exception as exc:
                logger.error("Automation engine tick error: %s", exc)
            await asyncio.sleep(5)
