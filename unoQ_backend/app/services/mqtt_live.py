"""Live MQTT listener + in-memory telemetry cache + WebSocket broadcaster."""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from typing import Any

import paho.mqtt.client as mqtt

logger = logging.getLogger("unoq_backend.mqtt_live")


class LiveMqttHub:
    """Maintains latest telemetry snapshot per device and pushes live events to WebSocket clients."""

    def __init__(self, host: str, port: int, username: str, password: str) -> None:
        self.host = host
        self.port = port
        self.latest_telemetry: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()
        self._ws_clients: set[asyncio.Queue[dict[str, Any]]] = set()
        self._loop: asyncio.AbstractEventLoop | None = None

        self._client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id="unoq_fastapi_live_hub",
            protocol=mqtt.MQTTv311,
        )
        if username:
            self._client.username_pw_set(username, password)
        self._client.on_connect = self._on_connect
        self._client.on_message = self._on_message

    def start(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        self._client.reconnect_delay_set(min_delay=1, max_delay=10)
        self._client.connect_async(self.host, self.port, keepalive=30)
        self._client.loop_start()

    def stop(self) -> None:
        try:
            self._client.loop_stop()
            self._client.disconnect()
        except Exception:
            pass

    def register_ws(self) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=100)
        self._ws_clients.add(q)
        return q

    def unregister_ws(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        self._ws_clients.discard(q)

    def _broadcast(self, event: dict[str, Any]) -> None:
        if not self._loop or not self._ws_clients:
            return
        for q in list(self._ws_clients):
            def _put(queue: asyncio.Queue[dict[str, Any]] = q, item: dict[str, Any] = event) -> None:
                if queue.full():
                    try:
                        queue.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                queue.put_nowait(item)

            self._loop.call_soon_threadsafe(_put)

    def _on_connect(self, client: mqtt.Client, _ud: Any, _flags: Any, rc: Any, _props: Any) -> None:
        if rc != 0:
            logger.warning("MQTT live hub connect rc=%s", rc)
            return
        client.subscribe(
            [
                ("unoq_gateway/validated/+/telemetry", 1),
                ("unoq_gateway/status/devices", 1),
                ("unoq_gateway/alerts/#", 1),
                ("unoq_gateway/events/onboarding", 1),
            ]
        )
        logger.info("FastAPI LiveMqttHub connected to %s:%s", self.host, self.port)

    def _on_message(self, _client: mqtt.Client, _ud: Any, msg: mqtt.MQTTMessage) -> None:
        if not msg.payload:
            return
        try:
            data = json.loads(msg.payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return
        if not isinstance(data, dict):
            return

        if msg.topic.startswith("unoq_gateway/validated/"):
            dev_id = str(data.get("device_id") or msg.topic.split("/")[2])
            with self._lock:
                self.latest_telemetry[dev_id] = data
            self._broadcast({"type": "telemetry", "device_id": dev_id, "data": data})
        elif msg.topic == "unoq_gateway/status/devices":
            dev_id = str(data.get("device_id", ""))
            if dev_id and str(data.get("status", "")).lower() == "offline":
                with self._lock:
                    self.latest_telemetry.pop(dev_id, None)
            self._broadcast({"type": "lwt", "data": data})
        elif msg.topic.startswith("unoq_gateway/alerts/"):
            self._broadcast({"type": "alert", "data": data})
        elif msg.topic == "unoq_gateway/events/onboarding":
            self._broadcast({"type": "onboarding_pending", "data": data})

    def get_snapshot(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            return dict(self.latest_telemetry)
