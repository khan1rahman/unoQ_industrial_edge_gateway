"""Entry point for the UNO Q Edge Gateway service."""

from __future__ import annotations

from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
from pathlib import Path
import signal
import socket
import threading
from urllib.parse import urlparse

from app.device_manager.repository import GatewayDatabase
from app.protocol_manager.mqtt_gatekeeper import GatekeeperConfig, MqttGatekeeper


@dataclass(frozen=True)
class GatewaySettings:
    """Runtime settings resolved from optional config JSON and environment variables."""

    gateway_id: str
    environment: str
    log_level: str
    heartbeat_interval_sec: int
    heartbeat_timeout_sec: int
    heartbeat_check_interval_sec: int
    default_zone: str
    default_subzone: str
    default_location: str
    topic_prefix: str
    onboarding_request_topic: str
    onboarding_status_topic: str
    health_host: str
    health_port: int
    mqtt_host: str
    mqtt_port: int
    mqtt_username: str
    mqtt_password: str
    factory_tokens_by_type: dict[str, str]
    require_ui_approval: bool
    influxdb_url: str
    sqlite_db_path: Path


def load_file_config(config_path: Path) -> dict:
    """Load non-sensitive JSON config if present; return empty dict otherwise."""
    if not config_path.is_file():
        return {}
    with config_path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    return data if isinstance(data, dict) else {}


def load_settings() -> GatewaySettings:
    """Resolve gateway settings with environment variables taking precedence."""
    config_path = Path(os.getenv("GATEWAY_CONFIG_PATH", "/app/config/gateway.json"))
    file_cfg = load_file_config(config_path)
    deps = file_cfg.get("dependencies", {}) if isinstance(file_cfg.get("dependencies"), dict) else {}
    defaults = file_cfg.get("defaults", {}) if isinstance(file_cfg.get("defaults"), dict) else {}
    topics = file_cfg.get("topics", {}) if isinstance(file_cfg.get("topics"), dict) else {}

    return GatewaySettings(
        gateway_id=os.getenv("GATEWAY_ID", str(file_cfg.get("gateway_id", "unoq_gateway_01"))),
        environment=os.getenv("GATEWAY_ENV", "development"),
        log_level=os.getenv("GATEWAY_LOG_LEVEL", "INFO").upper(),
        heartbeat_interval_sec=max(
            5,
            int(os.getenv("GATEWAY_HEARTBEAT_INTERVAL_SEC", file_cfg.get("heartbeat_interval_sec", 30))),
        ),
        heartbeat_timeout_sec=max(
            5,
            int(os.getenv("GATEWAY_HEARTBEAT_TIMEOUT_SEC", file_cfg.get("heartbeat_timeout_sec", 60))),
        ),
        heartbeat_check_interval_sec=max(
            1,
            int(os.getenv("GATEWAY_HEARTBEAT_CHECK_INTERVAL_SEC", file_cfg.get("heartbeat_check_interval_sec", 5))),
        ),
        default_zone=os.getenv("GATEWAY_DEFAULT_ZONE", str(defaults.get("zone", "zone01"))),
        default_subzone=os.getenv("GATEWAY_DEFAULT_SUBZONE", str(defaults.get("subzone", "subzone01"))),
        default_location=os.getenv("GATEWAY_DEFAULT_LOCATION", str(defaults.get("location", "default"))),
        topic_prefix=str(topics.get("prefix", "unoq_gateway")),
        onboarding_request_topic=str(topics.get("onboarding_request", "unoq_gateway/request/onboarding/")),
        onboarding_status_topic=str(topics.get("onboarding_status", "unoq_gateway/status/onboarding")),
        health_host=os.getenv("GATEWAY_HEALTH_HOST", "0.0.0.0"),
        health_port=int(os.getenv("GATEWAY_HEALTH_PORT", "8090")),
        mqtt_host=os.getenv("MQTT_BROKER_HOST", str(deps.get("mqtt_host", "mosquitto"))),
        mqtt_port=int(os.getenv("MQTT_BROKER_PORT", deps.get("mqtt_port", 1883))),
        mqtt_username=os.getenv("MQTT_BROKER_USERNAME", ""),
        mqtt_password=os.getenv("MQTT_BROKER_PASSWORD", ""),
        factory_tokens_by_type={
            "sensor": os.getenv("FACTORY_ONBOARDING_TOKEN", "").strip(),
            "relay_module": os.getenv("FACTORY_ONBOARDING_TOKEN_RELAY", "").strip(),
        },
        require_ui_approval=os.getenv("GATEWAY_REQUIRE_UI_APPROVAL", "true").strip().lower() in ("1", "true", "yes"),
        influxdb_url=os.getenv("INFLUXDB_URL", str(deps.get("influxdb_url", "http://influxdb:8086"))),
        sqlite_db_path=Path(os.getenv("SQLITE_DB_PATH", "/var/lib/unoq_gateway/gateway.db")),
    )


def check_tcp_endpoint(host: str, port: int, timeout_sec: float = 2.0) -> bool:
    """Return True when a TCP connection to host:port succeeds."""
    try:
        with socket.create_connection((host, port), timeout=timeout_sec):
            return True
    except OSError:
        return False


def parse_host_port(url: str, default_port: int) -> tuple[str, int]:
    """Extract hostname and port from an HTTP URL."""
    parsed = urlparse(url)
    host = parsed.hostname or "influxdb"
    port = parsed.port or (443 if parsed.scheme == "https" else default_port)
    return host, port


def start_http_server(
    settings: GatewaySettings,
    repo: GatewayDatabase,
    gatekeeper: MqttGatekeeper,
) -> ThreadingHTTPServer:
    """Start HTTP health and internal device inspection server."""

    class GatewayHandler(BaseHTTPRequestHandler):
        def _send_json(self, code: int, data: dict) -> None:
            payload = json.dumps(data).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/health":
                counts = repo.get_counts()
                faults = gatekeeper.get_active_sensor_faults()
                self._send_json(
                    200,
                    {
                        "status": "ok",
                        "mode": "gatekeeper",
                        "gateway_id": settings.gateway_id,
                        "environment": settings.environment,
                        "mqtt_connected": gatekeeper.is_connected,
                        "sensor_fault_devices": len(faults),
                        **counts,
                    },
                )
                return

            if self.path == "/devices":
                faults = gatekeeper.get_active_sensor_faults()
                auth_devs = repo.list_authenticated_devices()
                for dev in auth_devs:
                    dev_faults = faults.get(dev["device_id"], [])
                    dev["sensor_faults"] = dev_faults
                    dev["sensor_status"] = "sensor_failure" if dev_faults else "ok"
                self._send_json(
                    200,
                    {
                        "defaults": repo.get_defaults(),
                        "authenticated_devices": auth_devs,
                        "denied_devices": repo.list_denied_devices(),
                        "active_sensor_faults": faults,
                    },
                )
                return

            if self.path == "/modbus/commands":
                self._send_json(200, {"commands": gatekeeper.pop_modbus_commands()})
                return

            if self.path.startswith("/modbus/rpc_result/"):
                req_id = self.path[len("/modbus/rpc_result/") :].strip("/")
                res = gatekeeper.pop_modbus_rpc_result(req_id)
                if not res:
                    self._send_json(404, {"error": "not_ready"})
                    return
                self._send_json(200, res)
                return

            if self.path == "/onboarding/pending":
                self._send_json(200, {"pending_devices": repo.list_pending_onboarding()})
                return

            self._send_json(404, {"error": "not_found"})

        def _read_json_body(self) -> dict | None:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            raw_body = self.rfile.read(max(0, length))
            try:
                body = json.loads(raw_body.decode("utf-8")) if raw_body else {}
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._send_json(400, {"error": "invalid_json"})
                return None
            if not isinstance(body, dict):
                self._send_json(400, {"error": "payload_must_be_json_object"})
                return None
            return body

        def do_POST(self) -> None:  # noqa: N802
            if self.path.startswith("/devices/") and self.path.endswith("/deny"):
                device_id = self.path[len("/devices/") : -len("/deny")].strip("/")
                removed = gatekeeper.revoke_device(device_id, reason="revoked_via_api")
                if not removed:
                    self._send_json(404, {"error": "device_not_found"})
                    return
                self._send_json(200, {"status": "denied", "device_id": device_id, "mac_id": removed["mac_id"]})
                return

            if self.path.startswith("/devices/") and self.path.endswith("/cmd"):
                device_id = self.path[len("/devices/") : -len("/cmd")].strip("/")
                body = self._read_json_body()
                if body is None:
                    return
                ok, reason = gatekeeper.publish_device_command(device_id, body)
                if not ok:
                    code = 404 if reason == "device_not_found" else (503 if reason == "mqtt_not_connected" else 400)
                    self._send_json(code, {"error": reason, "device_id": device_id})
                    return
                self._send_json(200, {"status": reason, "device_id": device_id, "command": body})
                return

            if self.path == "/modbus/telemetry":
                body = self._read_json_body()
                if body is None:
                    return
                slave_id = int(body.get("slave_id", 1))
                ok = bool(body.get("ok", False))
                telemetry = body.get("telemetry") if isinstance(body.get("telemetry"), dict) else None
                error = str(body.get("error", ""))
                res = gatekeeper.ingest_modbus_telemetry(slave_id=slave_id, ok=ok, telemetry=telemetry, error=error)
                self._send_json(200, res)
                return

            if self.path == "/modbus/rpc_result":
                body = self._read_json_body()
                if body is None:
                    return
                req_id = str(body.get("request_id", "")).strip()
                if not req_id:
                    self._send_json(400, {"error": "request_id_required"})
                    return
                gatekeeper.record_modbus_rpc_result(req_id, body)
                self._send_json(200, {"status": "stored"})
                return

            if self.path == "/events/nodered":
                body = self._read_json_body()
                if body is None:
                    return
                device_id = str(body.get("device_id", "")).strip()
                event_type = str(body.get("event_type", "")).strip()
                if not device_id or not event_type:
                    self._send_json(400, {"error": "device_id_and_event_type_required"})
                    return
                raw_sensors = body.get("failed_sensors")
                failed_sensors = [str(s) for s in raw_sensors] if isinstance(raw_sensors, list) else None
                res = repo.record_nodered_event(
                    device_id=device_id,
                    event_type=event_type,
                    status=str(body.get("status", "")),
                    failed_sensors=failed_sensors,
                    reason=str(body.get("reason", "")),
                )
                self._send_json(200, res)
                return

            if self.path.startswith("/onboarding/") and self.path.endswith("/approve"):
                device_id = self.path[len("/onboarding/") : -len("/approve")].strip("/")
                body = self._read_json_body()
                if body is None:
                    return
                ok, reason, row = gatekeeper.approve_pending_device(
                    device_id=device_id,
                    zone=str(body.get("zone", "")).strip() or None,
                    subzone=str(body.get("subzone", "")).strip() or None,
                    location=str(body.get("location", "")).strip() or None,
                )
                if not ok:
                    code = 404 if reason == "pending_device_not_found" else 500
                    self._send_json(code, {"error": reason, "device_id": device_id})
                    return
                self._send_json(200, {"status": "approved", "device": row})
                return

            if self.path.startswith("/onboarding/") and self.path.endswith("/reject"):
                device_id = self.path[len("/onboarding/") : -len("/reject")].strip("/")
                body = self._read_json_body()
                if body is None:
                    return
                ok, reason = gatekeeper.reject_pending_device(
                    device_id=device_id,
                    reason=str(body.get("reason", "rejected_by_ui")).strip() or "rejected_by_ui",
                )
                if not ok:
                    self._send_json(404, {"error": reason, "device_id": device_id})
                    return
                self._send_json(200, {"status": "rejected", "device_id": device_id})
                return

            self._send_json(404, {"error": "not_found"})

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

    server = ThreadingHTTPServer((settings.health_host, settings.health_port), GatewayHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True, name="http-server")
    thread.start()
    return server


def main() -> int:
    """Run the UNO Q Edge Gateway lifecycle until SIGTERM or SIGINT."""
    settings = load_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level, logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    logger = logging.getLogger("unoq_gateway.core")

    repo = GatewayDatabase(settings.sqlite_db_path)
    repo.initialize(
        default_zone=settings.default_zone,
        default_subzone=settings.default_subzone,
        default_location=settings.default_location,
    )

    gatekeeper = MqttGatekeeper(
        config=GatekeeperConfig(
            gateway_id=settings.gateway_id,
            mqtt_host=settings.mqtt_host,
            mqtt_port=settings.mqtt_port,
            mqtt_username=settings.mqtt_username,
            mqtt_password=settings.mqtt_password,
            factory_tokens_by_type=settings.factory_tokens_by_type,
            onboarding_request_topic=settings.onboarding_request_topic,
            onboarding_status_topic=settings.onboarding_status_topic,
            topic_prefix=settings.topic_prefix,
            heartbeat_timeout_sec=settings.heartbeat_timeout_sec,
            heartbeat_check_interval_sec=settings.heartbeat_check_interval_sec,
            require_ui_approval=settings.require_ui_approval,
        ),
        repo=repo,
    )
    gatekeeper.start()

    http_server = start_http_server(settings, repo, gatekeeper)
    logger.info(
        "Gateway gatekeeper started (gateway_id=%s, sqlite=%s, heartbeat_timeout=%ss)",
        settings.gateway_id,
        settings.sqlite_db_path,
        settings.heartbeat_timeout_sec,
    )

    stop_event = threading.Event()

    def handle_signal(signum: int, _frame: object) -> None:
        logger.info("Received signal %s; shutting down gateway", signum)
        stop_event.set()

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)

    influx_host, influx_port = parse_host_port(settings.influxdb_url, 8086)

    try:
        while not stop_event.is_set():
            mqtt_ok = check_tcp_endpoint(settings.mqtt_host, settings.mqtt_port)
            influx_ok = check_tcp_endpoint(influx_host, influx_port)
            counts = repo.get_counts()
            logger.info(
                "Heartbeat: mosquitto=%s (client=%s), influxdb=%s, auth_devices=%s, online=%s, denied=%s",
                "reachable" if mqtt_ok else "unreachable",
                "connected" if gatekeeper.is_connected else "disconnected",
                "reachable" if influx_ok else "unreachable",
                counts["authenticated_devices"],
                counts["online_devices"],
                counts["denied_devices"],
            )
            stop_event.wait(settings.heartbeat_interval_sec)
    finally:
        gatekeeper.stop()
        http_server.shutdown()
        http_server.server_close()
        logger.info("Gateway stopped cleanly")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
