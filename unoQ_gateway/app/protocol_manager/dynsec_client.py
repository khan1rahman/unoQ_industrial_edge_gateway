"""Mosquitto Dynamic Security ($CONTROL/dynamic-security/v1) client helper."""

from __future__ import annotations

import json
import logging
import queue
import threading
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import paho.mqtt.client as mqtt


DYNSEC_COMMAND_TOPIC = "$CONTROL/dynamic-security/v1"
DYNSEC_RESPONSE_TOPIC = "$CONTROL/dynamic-security/v1/response"

logger = logging.getLogger("unoq_gateway.dynsec")


def build_device_role_acls(
    *,
    heartbeat_topic: str,
    status_topic: str,
    uplink_topic: str,
    downlink_topic: str,
) -> list[dict[str, Any]]:
    """Build least-privilege literal ACL rules for an authenticated device."""
    return [
        {"acltype": "publishClientSend", "topic": uplink_topic, "allow": True},
        {"acltype": "publishClientSend", "topic": heartbeat_topic, "allow": True},
        {"acltype": "publishClientSend", "topic": status_topic, "allow": True},
        {"acltype": "subscribeLiteral", "topic": downlink_topic, "allow": True},
        {"acltype": "publishClientReceive", "topic": downlink_topic, "allow": True},
        {"acltype": "unsubscribeLiteral", "topic": downlink_topic, "allow": True},
    ]


class DynsecClient:
    """Synchronous command wrapper over Mosquitto's $CONTROL/dynamic-security/v1 topic."""

    def __init__(self, mqtt_client: mqtt.Client, timeout_sec: float = 5.0) -> None:
        self._client = mqtt_client
        self._timeout_sec = timeout_sec
        self._lock = threading.Lock()
        self._responses: queue.Queue[dict[str, Any]] = queue.Queue()

    def handle_response_message(self, payload_bytes: bytes) -> None:
        """Push a response JSON payload received on $CONTROL/dynamic-security/v1/response."""
        try:
            data = json.loads(payload_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            logger.warning("Ignoring malformed Dynamic Security response")
            return
        if isinstance(data, dict):
            self._responses.put(data)

    def send_commands(self, commands: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Publish Dynamic Security commands and return the ordered response entries."""
        with self._lock:
            while not self._responses.empty():
                try:
                    self._responses.get_nowait()
                except queue.Empty:
                    break

            info = self._client.publish(
                DYNSEC_COMMAND_TOPIC,
                payload=json.dumps({"commands": commands}),
                qos=1,
            )
            info.wait_for_publish(timeout=self._timeout_sec)

            try:
                resp = self._responses.get(timeout=self._timeout_sec)
            except queue.Empty as exc:
                raise TimeoutError("Timed out waiting for Mosquitto Dynamic Security response") from exc

            entries = resp.get("responses", [])
            return entries if isinstance(entries, list) else []

    def provision_device(
        self,
        *,
        device_id: str,
        password: str,
        heartbeat_topic: str,
        status_topic: str,
        uplink_topic: str,
        downlink_topic: str,
    ) -> None:
        """Create or update a scoped Dynamic Security role and client for an authenticated device."""
        role_name = f"role_{device_id}"
        acls = build_device_role_acls(
            heartbeat_topic=heartbeat_topic,
            status_topic=status_topic,
            uplink_topic=uplink_topic,
            downlink_topic=downlink_topic,
        )

        role_resp = self.send_commands([{"command": "createRole", "rolename": role_name, "acls": acls}])
        if role_resp and role_resp[0].get("error"):
            err = str(role_resp[0]["error"])
            if "exists" in err.lower():
                mod_resp = self.send_commands([{"command": "modifyRole", "rolename": role_name, "acls": acls}])
                if mod_resp and mod_resp[0].get("error"):
                    raise RuntimeError(f"Dynamic Security modifyRole failed: {mod_resp[0]['error']}")
            else:
                raise RuntimeError(f"Dynamic Security createRole failed: {err}")

        client_resp = self.send_commands(
            [
                {
                    "command": "createClient",
                    "username": device_id,
                    "password": password,
                    "roles": [{"rolename": role_name, "priority": 1}],
                }
            ]
        )
        if client_resp and client_resp[0].get("error"):
            err = str(client_resp[0]["error"])
            if "exists" in err.lower():
                upd_resp = self.send_commands(
                    [
                        {
                            "command": "modifyClient",
                            "username": device_id,
                            "password": password,
                            "roles": [{"rolename": role_name, "priority": 1}],
                        },
                        {"command": "enableClient", "username": device_id},
                    ]
                )
                for item in upd_resp:
                    item_err = str(item.get("error", ""))
                    if item_err:
                        raise RuntimeError(f"Dynamic Security client update failed: {item_err}")
            else:
                raise RuntimeError(f"Dynamic Security createClient failed: {err}")

    def disable_device_client(self, device_id: str) -> None:
        """Disable a denied/revoked device client in Mosquitto Dynamic Security if present."""
        if not device_id:
            return
        resp = self.send_commands([{"command": "disableClient", "username": device_id}])
        if resp and resp[0].get("error"):
            err = str(resp[0]["error"])
            if "not found" not in err.lower():
                logger.warning("Dynamic Security disableClient(%s): %s", device_id, err)
