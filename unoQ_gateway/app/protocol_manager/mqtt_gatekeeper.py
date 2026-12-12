"""MQTT onboarding, payload gatekeeper, and heartbeat/LWT monitoring service."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import logging
import secrets
import string
import threading
from typing import Any

import paho.mqtt.client as mqtt

from app.data_normalizer.validator import (
    validate_modbus_command,
    validate_onboarding_request,
    validate_relay_command,
    validate_telemetry_payload,
)
from app.device_manager.repository import GatewayDatabase, utc_now_iso
from app.protocol_manager.dynsec_client import DYNSEC_RESPONSE_TOPIC, DynsecClient


ALPHANUM = string.ascii_letters + string.digits
logger = logging.getLogger("unoq_gateway.mqtt_gatekeeper")


@dataclass(frozen=True)
class GatekeeperConfig:
    """Configuration values for the MQTT gatekeeper engine."""

    gateway_id: str
    mqtt_host: str
    mqtt_port: int
    mqtt_username: str
    mqtt_password: str
    factory_tokens_by_type: dict[str, str]
    onboarding_request_topic: str
    onboarding_status_topic: str
    topic_prefix: str
    heartbeat_timeout_sec: int
    heartbeat_check_interval_sec: int
    shared_lwt_topic: str = "unoq_gateway/status/devices"
    require_ui_approval: bool = False


def generate_device_password(length: int = 32) -> str:
    """Generate a cryptographically random per-device MQTT password."""
    return "".join(secrets.choice(ALPHANUM) for _ in range(length))


class MqttGatekeeper:
    """Manages MQTT onboarding, Mosquitto Dynamic Security, telemetry gating, and heartbeat watchdog."""

    def __init__(self, config: GatekeeperConfig, repo: GatewayDatabase) -> None:
        self.config = config
        self.repo = repo
        self.connected_event = threading.Event()
        self._stop_event = threading.Event()
        self._worker_lock = threading.Lock()
        self._faults_lock = threading.Lock()
        self._active_sensor_faults: dict[str, list[str]] = {}
        self._modbus_cmd_lock = threading.Lock()
        self._modbus_cmd_queue: deque[dict[str, Any]] = deque(maxlen=64)
        self._modbus_rpc_results: dict[str, dict[str, Any]] = {}
        self._watchdog_thread: threading.Thread | None = None

        self._client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"{config.gateway_id}_gatekeeper",
            protocol=mqtt.MQTTv311,
        )
        if config.mqtt_username:
            self._client.username_pw_set(config.mqtt_username, config.mqtt_password)

        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_message = self._on_message
        self.dynsec = DynsecClient(self._client)

    @property
    def is_connected(self) -> bool:
        """Return True when the MQTT client is currently connected to Mosquitto."""
        return self.connected_event.is_set()

    def get_active_sensor_faults(self) -> dict[str, list[str]]:
        """Return a snapshot of active sensor-fault alerts keyed by device_id."""
        with self._faults_lock:
            return {k: list(v) for k, v in self._active_sensor_faults.items()}

    def start(self) -> None:
        """Connect to Mosquitto, start the MQTT network loop and heartbeat watchdog."""
        self._stop_event.clear()
        self._client.reconnect_delay_set(min_delay=1, max_delay=15)
        self._client.connect_async(self.config.mqtt_host, self.config.mqtt_port, keepalive=30)
        self._client.loop_start()
        self._watchdog_thread = threading.Thread(
            target=self._heartbeat_watchdog_loop,
            daemon=True,
            name="heartbeat-watchdog",
        )
        self._watchdog_thread.start()

    def stop(self) -> None:
        """Stop the watchdog thread and disconnect cleanly from Mosquitto."""
        self._stop_event.set()
        if self._watchdog_thread is not None:
            self._watchdog_thread.join(timeout=5.0)
        self._client.loop_stop()
        try:
            self._client.disconnect()
        except Exception:
            pass

    def _on_connect(
        self,
        client: mqtt.Client,
        _userdata: Any,
        _flags: Any,
        reason_code: Any,
        _properties: Any,
    ) -> None:
        if reason_code != 0:
            logger.error("MQTT connect failed with reason_code=%s", reason_code)
            self.connected_event.clear()
            return

        prefix = self.config.topic_prefix
        subscriptions = [
            (DYNSEC_RESPONSE_TOPIC, 1),
            (self.config.onboarding_request_topic, 1),
            (self.config.shared_lwt_topic, 1),
            (f"{prefix}/+/+/+/telemetry/+/+", 1),
            (f"{prefix}/+/+/+/heartbeat/+/+", 1),
            (f"{prefix}/+/+/+/status/+/+", 1),
            (f"{prefix}/+/+/+/cmd/modbus/+", 1),
        ]
        client.subscribe(subscriptions)
        self.connected_event.set()
        logger.info("Connected to Mosquitto (%s:%s); subscribed to onboarding & gatekeeper topics",
                    self.config.mqtt_host, self.config.mqtt_port)

        threading.Thread(target=self._sync_denied_on_connect, daemon=True, name="dynsec-sync").start()

    def _on_disconnect(
        self,
        _client: mqtt.Client,
        _userdata: Any,
        _disconnect_flags: Any,
        reason_code: Any,
        _properties: Any,
    ) -> None:
        self.connected_event.clear()
        if not self._stop_event.is_set():
            logger.warning("Disconnected from Mosquitto (reason_code=%s); auto-reconnect active", reason_code)

    def _sync_denied_on_connect(self) -> None:
        """Ensure any denied device_ids persisted in SQLite stay disabled in Dynamic Security."""
        for dev_id in self.repo.list_denied_device_ids():
            try:
                self.dynsec.disable_device_client(dev_id)
            except Exception as exc:
                logger.warning("Failed to sync denied client %s: %s", dev_id, exc)

    def _on_message(self, _client: mqtt.Client, _userdata: Any, msg: mqtt.MQTTMessage) -> None:
        if msg.topic == DYNSEC_RESPONSE_TOPIC:
            self.dynsec.handle_response_message(msg.payload)
            return

        if msg.topic == self.config.onboarding_request_topic:
            threading.Thread(
                target=self._handle_onboarding_message,
                args=(msg.payload,),
                daemon=True,
                name="onboard-worker",
            ).start()
            return

        if msg.topic == self.config.shared_lwt_topic:
            self._handle_shared_lwt_message(msg.payload)
            return

        if "/cmd/modbus/" in msg.topic:
            self._handle_mqtt_modbus_cmd(msg.topic, msg.payload)
            return

        self._handle_operational_message(msg.topic, msg.payload)

    def _handle_onboarding_message(self, raw_payload: bytes) -> None:
        """Authenticate an onboarding request, update SQLite & Dynsec, and reply on status/onboarding."""
        try:
            payload = json.loads(raw_payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            logger.warning("Rejected non-JSON onboarding payload")
            return

        with self._worker_lock:
            result = validate_onboarding_request(
                payload=payload,
                repo=self.repo,
                factory_tokens_by_type=self.config.factory_tokens_by_type,
            )

            if not result.ok:
                if result.mac_id:
                    self.repo.record_denied_device(
                        mac_id=result.mac_id,
                        device_id=result.device_id,
                        device_type=result.device_type,
                        reason=result.reason,
                    )
                if result.device_id:
                    try:
                        self.dynsec.disable_device_client(result.device_id)
                    except Exception as exc:
                        logger.warning("Dynsec disable failed for %s: %s", result.device_id, exc)

                self.repo.record_event("onboarding_denied", result.device_id, result.mac_id, result.reason)
                logger.warning(
                    "Onboarding denied (device_id=%s, mac_id=%s, reason=%s)",
                    result.device_id,
                    result.mac_id,
                    result.reason,
                )
                denial_msg = {
                    "device_id": result.device_id,
                    "mac_id": result.mac_id,
                    "status": "denied",
                    "reason": result.reason,
                }
                self._client.publish(
                    self.config.onboarding_status_topic,
                    payload=json.dumps(denial_msg),
                    qos=1,
                    retain=False,
                )
                return

            assert result.device_id and result.mac_id and result.device_type and result.payload_schema
            defaults = self.repo.get_defaults()
            existing_auth = self.repo.get_authenticated_device(result.device_id)
            pending_row = self.repo.get_pending_onboarding(result.device_id)

            if self.config.require_ui_approval and not existing_auth and (not pending_row or pending_row["status"] != "approved"):
                self.repo.upsert_pending_onboarding(
                    device_id=result.device_id,
                    mac_id=result.mac_id,
                    device_type=result.device_type,
                    payload_schema=result.payload_schema,
                )
                self.repo.record_event("onboarding_pending", result.device_id, result.mac_id, "awaiting_ui_approval")
                logger.info("Onboarding pending UI approval for %s (mac=%s)", result.device_id, result.mac_id)
                self._client.publish(
                    f"{self.config.topic_prefix}/events/onboarding",
                    payload=json.dumps(
                        {
                            "device_id": result.device_id,
                            "mac_id": result.mac_id,
                            "device_type": result.device_type,
                            "payload_schema": result.payload_schema,
                            "status": "pending",
                        }
                    ),
                    qos=1,
                    retain=False,
                )
                return

            zone = (pending_row.get("assigned_zone") if pending_row else None) or defaults["zone"]
            subzone = (pending_row.get("assigned_subzone") if pending_row else None) or defaults["subzone"]
            location = (pending_row.get("assigned_location") if pending_row else None) or defaults["location"]
            self._provision_and_confirm_device(
                device_id=result.device_id,
                mac_id=result.mac_id,
                device_type=result.device_type,
                payload_schema=result.payload_schema,
                zone=zone,
                subzone=subzone,
                location=location,
            )

    def _provision_and_confirm_device(
        self,
        *,
        device_id: str,
        mac_id: str,
        device_type: str,
        payload_schema: str,
        zone: str,
        subzone: str,
        location: str,
    ) -> dict[str, Any] | None:
        """Provision Dynamic Security credentials, persist authenticated device, and publish confirmation."""
        prefix = self.config.topic_prefix
        heartbeat_topic = f"{prefix}/{zone}/{subzone}/{location}/heartbeat/{device_type}/{device_id}"
        status_topic = self.config.shared_lwt_topic
        uplink_topic = f"{prefix}/{zone}/{subzone}/{location}/telemetry/{device_type}/{device_id}"
        downlink_topic = f"{prefix}/{zone}/{subzone}/{location}/cmd/{device_type}/{device_id}"
        validated_topic = f"{prefix}/validated/{device_id}/telemetry"

        device_password = generate_device_password(32)
        try:
            self.dynsec.provision_device(
                device_id=device_id,
                password=device_password,
                heartbeat_topic=heartbeat_topic,
                status_topic=status_topic,
                uplink_topic=uplink_topic,
                downlink_topic=downlink_topic,
            )
        except Exception as exc:
            logger.error("Failed to provision Dynamic Security for %s: %s", device_id, exc)
            self.repo.record_event("onboarding_error", device_id, mac_id, str(exc))
            return None

        row = self.repo.upsert_authenticated_device(
            device_id=device_id,
            mac_id=mac_id,
            device_type=device_type,
            payload_schema=payload_schema,
            zone=zone,
            subzone=subzone,
            location=location,
            heartbeat_topic=heartbeat_topic,
            status_topic=status_topic,
            uplink_topic=uplink_topic,
            downlink_topic=downlink_topic,
            validated_topic=validated_topic,
        )
        self.repo.record_event("onboarding_accepted", device_id, mac_id, "authenticated")
        logger.info("Authenticated & provisioned device %s (mac=%s)", device_id, mac_id)

        confirmation = {
            "device_id": device_id,
            "mac_id": mac_id,
            "device_type": device_type,
            "payload_schema": payload_schema,
            "status": "authenticated",
            "mqtt_username": device_id,
            "mqtt_password": device_password,
            "heartbeat_timeout_sec": self.config.heartbeat_timeout_sec,
            "topics": {
                "heartbeat": heartbeat_topic,
                "status": status_topic,
                "lwt": status_topic,
                "uplink": uplink_topic,
                "downlink": downlink_topic,
            },
        }
        if self.is_connected:
            self._client.publish(
                self.config.onboarding_status_topic,
                payload=json.dumps(confirmation),
                qos=1,
                retain=False,
            )
        return row

    def approve_pending_device(
        self,
        device_id: str,
        zone: str | None = None,
        subzone: str | None = None,
        location: str | None = None,
    ) -> tuple[bool, str, dict[str, Any] | None]:
        """Approve a pending onboarding request from UI and provision it immediately."""
        with self._worker_lock:
            pending = self.repo.get_pending_onboarding(device_id)
            if not pending:
                return False, "pending_device_not_found", None
            defaults = self.repo.get_defaults()
            final_zone = (zone or "").strip() or defaults["zone"]
            final_subzone = (subzone or "").strip() or defaults["subzone"]
            final_location = (location or "").strip() or defaults["location"]
            self.repo.resolve_pending_onboarding(
                device_id=device_id,
                status="approved",
                zone=final_zone,
                subzone=final_subzone,
                location=final_location,
            )
            row = self._provision_and_confirm_device(
                device_id=pending["device_id"],
                mac_id=pending["mac_id"],
                device_type=pending["device_type"],
                payload_schema=pending["payload_schema"],
                zone=final_zone,
                subzone=final_subzone,
                location=final_location,
            )
            if not row:
                return False, "dynsec_provision_failed", None
            return True, "approved", row

    def reject_pending_device(self, device_id: str, reason: str = "rejected_by_ui") -> tuple[bool, str]:
        """Reject a pending onboarding request from UI and blacklist its MAC."""
        with self._worker_lock:
            pending = self.repo.get_pending_onboarding(device_id)
            if not pending:
                return False, "pending_device_not_found"
            self.repo.resolve_pending_onboarding(device_id=device_id, status="rejected")
            self.repo.record_denied_device(
                mac_id=pending["mac_id"],
                device_id=device_id,
                device_type=pending["device_type"],
                reason=reason,
            )
            if self.is_connected:
                self.dynsec.disable_device_client(device_id)
                self._client.publish(
                    self.config.onboarding_status_topic,
                    payload=json.dumps(
                        {
                            "device_id": device_id,
                            "mac_id": pending["mac_id"],
                            "status": "denied",
                            "reason": reason,
                        }
                    ),
                    qos=1,
                    retain=False,
                )
            self.repo.record_event("onboarding_rejected", device_id, pending["mac_id"], reason)
            return True, "rejected"

    def _handle_operational_message(self, topic: str, raw_payload: bytes) -> None:
        """Process operational telemetry, heartbeat, and status/LWT messages."""
        parts = topic.split("/")
        if len(parts) != 7 or parts[0] != self.config.topic_prefix:
            return
        _, zone, subzone, location, channel, device_type, device_id = parts

        dev = self.repo.get_authenticated_device(device_id)
        if not dev:
            logger.warning("Ignoring %s message from unauthenticated device_id=%s", channel, device_id)
            return

        if (
            dev["zone"] != zone
            or dev["subzone"] != subzone
            or dev["location"] != location
            or dev["device_type"] != device_type
        ):
            logger.warning("Topic metadata mismatch for device_id=%s on topic=%s", device_id, topic)
            return

        if channel == "telemetry":
            self._process_telemetry(dev, raw_payload)
        elif channel == "heartbeat":
            self._process_heartbeat(dev, raw_payload)
        elif channel == "status":
            self._process_status(dev, raw_payload)

    def _process_telemetry(self, dev: dict[str, Any], raw_payload: bytes) -> None:
        try:
            payload = json.loads(raw_payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self.repo.record_event("telemetry_rejected", dev["device_id"], dev["mac_id"], "invalid_json")
            return

        schema_row = self.repo.get_schema(dev["payload_schema"])
        if not schema_row:
            self.repo.record_event("telemetry_rejected", dev["device_id"], dev["mac_id"], "missing_schema")
            return

        res = validate_telemetry_payload(payload, dev, schema_row)
        if not res.ok:
            self.repo.record_event("telemetry_rejected", dev["device_id"], dev["mac_id"], res.reason)
            logger.warning("Rejected telemetry from %s: %s", dev["device_id"], res.reason)
            return

        self._update_sensor_fault_state(dev, res.faulty_sensors)

        if res.normalized is None:
            # All sensor channels reported -1; never route failed readings to InfluxDB or SQLite.
            return

        self.repo.mark_telemetry(dev["device_id"])
        self._client.publish(
            dev["validated_topic"],
            payload=json.dumps(res.normalized),
            qos=1,
            retain=False,
        )

    def _update_sensor_fault_state(self, dev: dict[str, Any], faulty_sensors: tuple[str, ...]) -> None:
        """Track active -1 sensor faults in memory and emit alerts on state transitions."""
        device_id = dev["device_id"]
        next_faults = sorted(set(faulty_sensors))

        with self._faults_lock:
            prev_faults = self._active_sensor_faults.get(device_id, [])
            if next_faults == prev_faults:
                return
            if next_faults:
                self._active_sensor_faults[device_id] = next_faults
            else:
                self._active_sensor_faults.pop(device_id, None)

        state = "active" if next_faults else "resolved"
        alert_topic = f"{self.config.topic_prefix}/alerts/{device_id}"
        alert_payload = {
            "device_id": device_id,
            "mac_id": dev["mac_id"],
            "device_type": dev["device_type"],
            "zone": dev["zone"],
            "subzone": dev["subzone"],
            "location": dev["location"],
            "alert_type": "sensor_fault",
            "state": state,
            "severity": "warning" if next_faults else "info",
            "faulty_sensors": next_faults,
            "timestamp_utc": utc_now_iso(),
        }
        if next_faults:
            logger.warning("Sensor fault alert (%s): %s -> %s", state, device_id, next_faults)
        else:
            logger.info("Sensor fault resolved for %s", device_id)

        if self.is_connected:
            self._client.publish(alert_topic, payload=json.dumps(alert_payload), qos=1, retain=True)

    def _process_heartbeat(self, dev: dict[str, Any], raw_payload: bytes) -> None:
        # Accept JSON payload containing matching device_id (or empty/simple heartbeat)
        text = raw_payload.decode("utf-8", errors="ignore").strip()
        if text.startswith("{"):
            try:
                hb = json.loads(text)
                if isinstance(hb, dict) and hb.get("device_id") and hb.get("device_id") != dev["device_id"]:
                    logger.warning("Heartbeat device_id mismatch for %s", dev["device_id"])
                    return
            except json.JSONDecodeError:
                return

        became_online, _ = self.repo.mark_heartbeat(dev["device_id"])
        if became_online:
            logger.info("Device %s transitioned to online", dev["device_id"])
            self._client.publish(
                dev["status_topic"],
                payload=json.dumps({"device_id": dev["device_id"], "status": "online"}),
                qos=1,
                retain=True,
            )

    def _process_status(self, dev: dict[str, Any], raw_payload: bytes) -> None:
        text = raw_payload.decode("utf-8", errors="ignore").strip()
        status_val: str | None = None
        if text.startswith("{"):
            try:
                obj = json.loads(text)
                if isinstance(obj, dict) and isinstance(obj.get("status"), str):
                    status_val = obj["status"].strip().lower()
            except json.JSONDecodeError:
                return
        elif text.lower() in ("online", "offline"):
            status_val = text.lower()

        if status_val in ("online", "offline") and dev["connection_status"] != status_val:
            self.repo.mark_status(dev["device_id"], status_val)
            self.repo.record_event("status_change", dev["device_id"], dev["mac_id"], f"status={status_val}")
            logger.info("Device %s status updated to %s", dev["device_id"], status_val)

    def _heartbeat_watchdog_loop(self) -> None:
        """Mark devices offline and publish LWT/status offline when heartbeat timeout expires."""
        check_interval = max(1, self.config.heartbeat_check_interval_sec)
        while not self._stop_event.wait(check_interval):
            try:
                cutoff = (
                    datetime.now(timezone.utc) - timedelta(seconds=self.config.heartbeat_timeout_sec)
                ).isoformat()
                stale_devices = self.repo.find_stale_online_devices(cutoff)
                for dev in stale_devices:
                    now = utc_now_iso()
                    self.repo.mark_status(dev["device_id"], "offline", now)
                    self.repo.record_event(
                        "heartbeat_timeout",
                        dev["device_id"],
                        dev["mac_id"],
                        f"no heartbeat for >{self.config.heartbeat_timeout_sec}s",
                    )
                    logger.warning(
                        "Heartbeat timeout (>%ss) for %s; publishing offline on %s",
                        self.config.heartbeat_timeout_sec,
                        dev["device_id"],
                        dev["status_topic"],
                    )
                    if self.is_connected:
                        self._client.publish(
                            dev["status_topic"],
                            payload=json.dumps(
                                {
                                    "device_id": dev["device_id"],
                                    "status": "offline",
                                    "reason": "heartbeat_timeout",
                                    "timestamp_utc": now,
                                }
                            ),
                            qos=1,
                            retain=True,
                        )
            except Exception as exc:
                logger.error("Heartbeat watchdog error: %s", exc)

    def revoke_device(self, device_id: str, reason: str = "revoked_by_admin") -> dict[str, Any] | None:
        """Deny an authenticated device in SQLite and disable its Mosquitto Dynamic Security client."""
        with self._worker_lock:
            removed = self.repo.deny_authenticated_device(device_id, reason)
            if not removed:
                return None
            with self._faults_lock:
                self._active_sensor_faults.pop(device_id, None)
            if self.is_connected:
                self.dynsec.disable_device_client(device_id)
                self._client.publish(
                    removed["status_topic"],
                    payload=json.dumps({"device_id": device_id, "status": "offline", "reason": reason}),
                    qos=1,
                    retain=True,
                )
            self.repo.record_event("device_revoked", device_id, removed["mac_id"], reason)
            return removed

    def _handle_shared_lwt_message(self, raw_payload: bytes) -> None:
        """Process online/offline LWT status messages published on the shared devices LWT topic."""
        try:
            obj = json.loads(raw_payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return
        if not isinstance(obj, dict):
            return
        device_id = obj.get("device_id")
        if not isinstance(device_id, str) or not device_id.strip():
            return
        dev = self.repo.get_authenticated_device(device_id.strip())
        if not dev:
            return
        self._process_status(dev, raw_payload)

    def publish_device_command(self, device_id: str, command_payload: dict[str, Any]) -> tuple[bool, str]:
        """Validate and publish a downlink command payload for an authenticated device."""
        dev = self.repo.get_authenticated_device(device_id)
        if not dev:
            return False, "device_not_found"
        if not self.is_connected:
            return False, "mqtt_not_connected"

        payload_to_send = command_payload
        if dev["device_type"] == "modbus_rtu":
            req_id = command_payload.get("request_id")
            cmd_to_validate = {k: v for k, v in command_payload.items() if k != "request_id"}
            ok, reason = validate_modbus_command(cmd_to_validate)
            if not ok:
                return False, reason
            normalized_cmd: dict[str, Any] = {}
            for k, v in cmd_to_validate.items():
                normalized_cmd[k] = v.strip().lower() if isinstance(v, str) else v
            slave_id = 1
            if device_id.startswith("modbus_slave_"):
                try:
                    slave_id = int(device_id.split("_")[-1])
                except ValueError:
                    slave_id = 1
            item: dict[str, Any] = {"device_id": device_id, "slave_id": slave_id, "command": normalized_cmd}
            if isinstance(req_id, str) and req_id.strip():
                item["request_id"] = req_id.strip()
            with self._modbus_cmd_lock:
                self._modbus_cmd_queue.append(item)
            self.repo.record_event("modbus_cmd_queued", device_id, dev["mac_id"], json.dumps(normalized_cmd))
            return True, "queued"

        if dev["payload_schema"] == "4ch_relay_module":
            ok, reason = validate_relay_command(command_payload)
            if not ok:
                return False, reason
            payload_to_send = {k: str(v).strip().lower() for k, v in command_payload.items()}

        self._client.publish(
            dev["downlink_topic"],
            payload=json.dumps(payload_to_send),
            qos=1,
            retain=False,
        )
        self.repo.record_event("command_dispatched", device_id, dev["mac_id"], json.dumps(payload_to_send))
        return True, "published"

    def _handle_mqtt_modbus_cmd(self, topic: str, raw_payload: bytes) -> None:
        """Queue Modbus commands published over MQTT cmd/modbus/<device_id>."""
        parts = topic.split("/")
        if len(parts) != 7 or parts[4] != "cmd" or parts[5] != "modbus":
            return
        device_id = parts[6]
        try:
            cmd_obj = json.loads(raw_payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return
        if isinstance(cmd_obj, dict):
            self.publish_device_command(device_id, cmd_obj)

    def pop_modbus_commands(self) -> list[dict[str, Any]]:
        """Return and clear pending Modbus downlink commands for the host poller."""
        with self._modbus_cmd_lock:
            cmds = list(self._modbus_cmd_queue)
            self._modbus_cmd_queue.clear()
            return cmds

    def record_modbus_rpc_result(self, request_id: str, data: dict[str, Any]) -> None:
        with self._modbus_cmd_lock:
            if len(self._modbus_rpc_results) > 100:
                self._modbus_rpc_results.clear()
            self._modbus_rpc_results[request_id] = data

    def pop_modbus_rpc_result(self, request_id: str) -> dict[str, Any] | None:
        with self._modbus_cmd_lock:
            return self._modbus_rpc_results.pop(request_id, None)

    def ingest_modbus_telemetry(
        self,
        slave_id: int,
        ok: bool,
        telemetry: dict[str, Any] | None = None,
        error: str = "",
    ) -> dict[str, Any]:
        """Record Modbus slave status/telemetry into SQLite, shared LWT, and validated MQTT."""
        device_id = f"modbus_slave_{slave_id}"
        mac_id = f"modbus_{slave_id:03d}"
        defaults = self.repo.get_defaults()
        zone = defaults["zone"]
        subzone = defaults["subzone"]
        location = defaults["location"]
        prefix = self.config.topic_prefix

        heartbeat_topic = f"{prefix}/{zone}/{subzone}/{location}/heartbeat/modbus/{device_id}"
        status_topic = self.config.shared_lwt_topic
        uplink_topic = f"{prefix}/{zone}/{subzone}/{location}/telemetry/modbus/{device_id}"
        downlink_topic = f"{prefix}/{zone}/{subzone}/{location}/cmd/modbus/{device_id}"
        validated_topic = f"{prefix}/validated/{device_id}/telemetry"

        dev = self.repo.get_authenticated_device(device_id)
        if not dev:
            dev = self.repo.upsert_authenticated_device(
                device_id=device_id,
                mac_id=mac_id,
                device_type="modbus_rtu",
                payload_schema="modbus_slave_v1",
                zone=zone,
                subzone=subzone,
                location=location,
                heartbeat_topic=heartbeat_topic,
                status_topic=status_topic,
                uplink_topic=uplink_topic,
                downlink_topic=downlink_topic,
                validated_topic=validated_topic,
            )
            self.repo.record_event("modbus_device_registered", device_id, mac_id, f"slave_id={slave_id}")

        if ok:
            became_online, _ = self.repo.mark_heartbeat(device_id)
            if became_online and self.is_connected:
                self._client.publish(
                    status_topic,
                    payload=json.dumps({"device_id": device_id, "status": "online"}),
                    qos=1,
                    retain=True,
                )
            if isinstance(telemetry, dict) and self.is_connected:
                enriched = {
                    "device_id": device_id,
                    "device_type": "modbus_rtu",
                    "slave_id": slave_id,
                    "zone": zone,
                    "subzone": subzone,
                    "location": location,
                    "quality": "ok",
                    **telemetry,
                }
                self._client.publish(validated_topic, payload=json.dumps(enriched), qos=1, retain=False)
            return {"status": "online", "device_id": device_id}

        if dev["connection_status"] != "offline":
            self.repo.mark_status(device_id, "offline")
            self.repo.record_event("modbus_poll_failed", device_id, mac_id, error or "poll_failed")
            if self.is_connected:
                self._client.publish(
                    status_topic,
                    payload=json.dumps({"device_id": device_id, "status": "offline", "reason": error or "poll_failed"}),
                    qos=1,
                    retain=True,
                )
        return {"status": "offline", "device_id": device_id, "error": error}
