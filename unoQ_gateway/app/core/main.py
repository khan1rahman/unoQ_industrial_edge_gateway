"""Minimal placeholder entry point for the UNO Q Edge Gateway container."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
from pathlib import Path
import signal
import socket
import sqlite3
import threading
from urllib.parse import urlparse


@dataclass(frozen=True)
class GatewaySettings:
    """Runtime settings resolved from optional config JSON and environment variables."""

    gateway_id: str
    environment: str
    log_level: str
    heartbeat_interval_sec: int
    health_host: str
    health_port: int
    mqtt_host: str
    mqtt_port: int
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

    return GatewaySettings(
        gateway_id=os.getenv("GATEWAY_ID", str(file_cfg.get("gateway_id", "unoq_gateway_01"))),
        environment=os.getenv("GATEWAY_ENV", "development"),
        log_level=os.getenv("GATEWAY_LOG_LEVEL", "INFO").upper(),
        heartbeat_interval_sec=max(
            5,
            int(os.getenv("GATEWAY_HEARTBEAT_INTERVAL_SEC", file_cfg.get("heartbeat_interval_sec", 30))),
        ),
        health_host=os.getenv("GATEWAY_HEALTH_HOST", "0.0.0.0"),
        health_port=int(os.getenv("GATEWAY_HEALTH_PORT", "8090")),
        mqtt_host=os.getenv("MQTT_BROKER_HOST", str(deps.get("mqtt_host", "mosquitto"))),
        mqtt_port=int(os.getenv("MQTT_BROKER_PORT", deps.get("mqtt_port", 1883))),
        influxdb_url=os.getenv("INFLUXDB_URL", str(deps.get("influxdb_url", "http://influxdb:8086"))),
        sqlite_db_path=Path(os.getenv("SQLITE_DB_PATH", "/var/lib/unoq_gateway/gateway.db")),
    )


def init_sqlite_storage(db_path: Path) -> None:
    """Verify SQLite volume accessibility and record placeholder startup timestamp."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path, timeout=5.0) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS gateway_metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            INSERT INTO gateway_metadata (key, value)
            VALUES ('last_placeholder_start_utc', ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (datetime.now(timezone.utc).isoformat(),),
        )
        conn.commit()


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


def start_health_server(settings: GatewaySettings) -> ThreadingHTTPServer:
    """Start an internal-only HTTP health server for container health checks."""

    class HealthHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            if self.path != "/health":
                self.send_response(404)
                self.end_headers()
                return
            payload = json.dumps(
                {
                    "status": "ok",
                    "mode": "placeholder",
                    "gateway_id": settings.gateway_id,
                    "environment": settings.environment,
                }
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            # Silence routine healthcheck access logs to preserve disk/log budget.
            return

    server = ThreadingHTTPServer((settings.health_host, settings.health_port), HealthHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True, name="health-server")
    thread.start()
    return server


def main() -> int:
    """Run the placeholder gateway lifecycle until SIGTERM or SIGINT."""
    settings = load_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level, logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    logger = logging.getLogger("unoq_gateway.placeholder")

    init_sqlite_storage(settings.sqlite_db_path)
    logger.info(
        "Gateway placeholder initialized (gateway_id=%s, env=%s, sqlite=%s)",
        settings.gateway_id,
        settings.environment,
        settings.sqlite_db_path,
    )

    health_server = start_health_server(settings)
    stop_event = threading.Event()

    def handle_signal(signum: int, _frame: object) -> None:
        logger.info("Received signal %s; shutting down gateway placeholder", signum)
        stop_event.set()

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)

    influx_host, influx_port = parse_host_port(settings.influxdb_url, 8086)

    try:
        while not stop_event.is_set():
            mqtt_ok = check_tcp_endpoint(settings.mqtt_host, settings.mqtt_port)
            influx_ok = check_tcp_endpoint(influx_host, influx_port)
            logger.info(
                "Heartbeat: mosquitto(%s:%s)=%s, influxdb(%s:%s)=%s",
                settings.mqtt_host,
                settings.mqtt_port,
                "reachable" if mqtt_ok else "unreachable",
                influx_host,
                influx_port,
                "reachable" if influx_ok else "unreachable",
            )
            stop_event.wait(settings.heartbeat_interval_sec)
    finally:
        health_server.shutdown()
        health_server.server_close()
        logger.info("Gateway placeholder stopped cleanly")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
