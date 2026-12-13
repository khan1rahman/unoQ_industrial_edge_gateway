"""AWS IoT Core mTLS Bridge with SQLite offline store-and-forward and downlink command relay."""

from __future__ import annotations

from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
from pathlib import Path
import signal
import sqlite3
import ssl
import threading
import time
from typing import Any

import httpx
import paho.mqtt.client as mqtt

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("unoq_aws_bridge")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class OutboxDB:
    """SQLite store-and-forward buffer for AWS IoT Core messages during WAN outages."""

    def __init__(self, db_path: Path, max_rows: int = 2000) -> None:
        self.db_path = db_path
        self.max_rows = max_rows
        self._lock = threading.Lock()

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        return conn

    def initialize(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS aws_outbox (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    topic TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    created_utc TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def enqueue(self, topic: str, payload: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO aws_outbox (topic, payload, created_utc) VALUES (?, ?, ?)",
                (topic, payload, utc_now_iso()),
            )
            conn.execute(
                """
                DELETE FROM aws_outbox
                WHERE id NOT IN (SELECT id FROM aws_outbox ORDER BY id DESC LIMIT ?)
                """,
                (self.max_rows,),
            )
            conn.commit()

    def peek_batch(self, limit: int = 25) -> list[tuple[int, str, str]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT id, topic, payload FROM aws_outbox ORDER BY id ASC LIMIT ?",
                (limit,),
            ).fetchall()
        return [(int(r["id"]), str(r["topic"]), str(r["payload"])) for r in rows]

    def delete_ids(self, ids: list[int]) -> None:
        if not ids:
            return
        placeholders = ",".join("?" for _ in ids)
        with self._lock, self._connect() as conn:
            conn.execute(f"DELETE FROM aws_outbox WHERE id IN ({placeholders})", ids)
            conn.commit()

    def count(self) -> int:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) FROM aws_outbox").fetchone()
        return int(row[0]) if row else 0

    def get_cloud_settings(self) -> dict[str, str]:
        with self._lock, self._connect() as conn:
            table = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='gateway_settings'"
            ).fetchone()
            if not table:
                return {}
            rows = conn.execute(
                "SELECT key, value FROM gateway_settings WHERE key LIKE 'cloud_%'"
            ).fetchall()
        return {str(r["key"]): str(r["value"]) for r in rows}


class AwsBridgeService:
    """Bridges local Mosquitto validated/alerts/LWT topics with AWS IoT Core over mTLS."""

    def __init__(self) -> None:
        self.enabled = os.getenv("AWS_IOT_ENABLED", "false").strip().lower() in ("1", "true", "yes")
        self.aws_endpoint = os.getenv("AWS_IOT_ENDPOINT", "").strip()
        self.aws_port = int(os.getenv("AWS_IOT_PORT", "8883"))
        self.aws_client_id = os.getenv("AWS_IOT_CLIENT_ID", "unoq_gateway_01").strip()
        self.aws_prefix = os.getenv("AWS_IOT_TOPIC_PREFIX", "unoq/unoq_gateway_01").strip().rstrip("/")

        self.certs_dir = Path(os.getenv("AWS_CERTS_CONTAINER_DIR", "/etc/aws_iot_certs"))
        self.ca_file = self.certs_dir / "AmazonRootCA1.pem"
        self.cert_file = self._pick_existing(
            self.certs_dir / "device_certificate.pem.crt",
            self.certs_dir / "device.pem.crt",
        )
        self.key_file = self.certs_dir / "private.pem.key"

        self.local_host = os.getenv("MQTT_BROKER_HOST", "mosquitto")
        self.local_port = int(os.getenv("MQTT_BROKER_PORT", "1883"))
        self.local_user = os.getenv("MQTT_BROKER_USERNAME", "")
        self.local_pass = os.getenv("MQTT_BROKER_PASSWORD", "")
        self.gateway_http_url = os.getenv("GATEWAY_HTTP_URL", "http://gateway:8090").rstrip("/")

        self.outbox = OutboxDB(Path(os.getenv("SQLITE_DB_PATH", "/var/lib/unoq_gateway/gateway.db")))
        self.outbox.initialize()

        self.local_connected = threading.Event()
        self.aws_connected = threading.Event()
        self._stop = threading.Event()
        self.mode = "standby"

        self._local_client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"{self.aws_client_id}_local_bridge",
            protocol=mqtt.MQTTv311,
        )
        if self.local_user:
            self._local_client.username_pw_set(self.local_user, self.local_pass)
        self._local_client.on_connect = self._on_local_connect
        self._local_client.on_message = self._on_local_message

        self._aws_client: mqtt.Client | None = None
        self._active_signature: tuple[Any, ...] | None = None
        self._load_runtime_config()

    @staticmethod
    def _pick_existing(primary: Path, fallback: Path) -> Path:
        return primary if primary.is_file() else fallback

    def _load_runtime_config(self) -> tuple[Any, ...]:
        db_cfg = self.outbox.get_cloud_settings()
        env_enabled = os.getenv("AWS_IOT_ENABLED", "false").strip().lower() in ("1", "true", "yes")
        raw_enabled = db_cfg.get("cloud_aws_iot_enabled")
        self.enabled = env_enabled if raw_enabled is None else raw_enabled.strip().lower() in ("1", "true", "yes")

        db_endpoint = db_cfg.get("cloud_aws_iot_endpoint", "").strip()
        self.aws_endpoint = db_endpoint or os.getenv("AWS_IOT_ENDPOINT", "").strip()

        raw_port = db_cfg.get("cloud_aws_iot_port", "").strip() or os.getenv("AWS_IOT_PORT", "8883")
        try:
            self.aws_port = int(raw_port)
        except ValueError:
            self.aws_port = 8883

        self.aws_client_id = (
            db_cfg.get("cloud_aws_iot_client_id", "").strip()
            or os.getenv("AWS_IOT_CLIENT_ID", "unoq_gateway_01").strip()
        )
        self.aws_prefix = (
            db_cfg.get("cloud_aws_iot_topic_prefix", "").strip()
            or os.getenv("AWS_IOT_TOPIC_PREFIX", "unoq/unoq_gateway_01").strip()
        ).rstrip("/")

        self.ca_file = self.certs_dir / "AmazonRootCA1.pem"
        self.cert_file = self._pick_existing(
            self.certs_dir / "device_certificate.pem.crt",
            self.certs_dir / "device.pem.crt",
        )
        self.key_file = self.certs_dir / "private.pem.key"

        mtimes = tuple(
            int(p.stat().st_mtime_ns) if p.is_file() else 0
            for p in (self.ca_file, self.cert_file, self.key_file)
        )
        return (
            self.enabled,
            self.aws_endpoint,
            self.aws_port,
            self.aws_client_id,
            self.aws_prefix,
            mtimes,
        )

    def _certs_ready(self) -> bool:
        for p in (self.ca_file, self.cert_file, self.key_file):
            if not p.is_file():
                return False
            if "<PASTE YOUR" in p.read_text(encoding="utf-8", errors="ignore"):
                return False
        return True

    def _aws_configured(self) -> bool:
        if not self.enabled:
            return False
        if not self.aws_endpoint or self.aws_endpoint.startswith("change_me") or "<PASTE" in self.aws_endpoint:
            return False
        return self._certs_ready()

    def _apply_config(self) -> None:
        sig = self._load_runtime_config()
        if sig == self._active_signature and self._aws_client is not None:
            return
        if sig == self._active_signature and self.mode == "standby":
            return
        self._active_signature = sig
        self._stop_aws_client()
        if self._aws_configured():
            self.mode = "active"
            self._start_aws_client()
        else:
            self.mode = "standby"
            logger.info(
                "AWS IoT Bridge in standby mode (enabled=%s, endpoint_set=%s, certs_ready=%s)",
                self.enabled,
                bool(self.aws_endpoint and not self.aws_endpoint.startswith("change_me")),
                self._certs_ready(),
            )

    def _stop_aws_client(self) -> None:
        self.aws_connected.clear()
        if self._aws_client:
            try:
                self._aws_client.loop_stop()
                self._aws_client.disconnect()
            except Exception:
                pass
            self._aws_client = None

    def _watch_config_loop(self) -> None:
        while not self._stop.wait(5.0):
            try:
                self._apply_config()
            except Exception as exc:
                logger.warning("Config reload error: %s", exc)

    def start(self) -> None:
        self._local_client.reconnect_delay_set(min_delay=1, max_delay=15)
        self._local_client.connect_async(self.local_host, self.local_port, keepalive=30)
        self._local_client.loop_start()

        self._apply_config()

        threading.Thread(target=self._flush_outbox_loop, daemon=True, name="aws-outbox-flush").start()
        threading.Thread(target=self._watch_config_loop, daemon=True, name="aws-config-watch").start()

    def _start_aws_client(self) -> None:
        client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=self.aws_client_id,
            protocol=mqtt.MQTTv311,
        )
        client.tls_set(
            ca_certs=str(self.ca_file),
            certfile=str(self.cert_file),
            keyfile=str(self.key_file),
            tls_version=ssl.PROTOCOL_TLSv1_2,
        )
        client.on_connect = self._on_aws_connect
        client.on_disconnect = self._on_aws_disconnect
        client.on_message = self._on_aws_message
        client.reconnect_delay_set(min_delay=2, max_delay=30)
        client.connect_async(self.aws_endpoint, self.aws_port, keepalive=60)
        client.loop_start()
        self._aws_client = client
        logger.info("Connecting to AWS IoT Core %s:%s as %s", self.aws_endpoint, self.aws_port, self.aws_client_id)

    def stop(self) -> None:
        self._stop.set()
        try:
            self._local_client.loop_stop()
            self._local_client.disconnect()
        except Exception:
            pass
        if self._aws_client:
            try:
                self._aws_client.loop_stop()
                self._aws_client.disconnect()
            except Exception:
                pass

    def _on_local_connect(self, client: mqtt.Client, _ud: Any, _flags: Any, rc: Any, _props: Any) -> None:
        if rc != 0:
            self.local_connected.clear()
            return
        client.subscribe(
            [
                ("unoq_gateway/validated/+/telemetry", 1),
                ("unoq_gateway/alerts/#", 1),
                ("unoq_gateway/status/devices", 1),
            ]
        )
        self.local_connected.set()
        logger.info("Connected to local Mosquitto (%s:%s)", self.local_host, self.local_port)

    def _on_local_message(self, _client: mqtt.Client, _ud: Any, msg: mqtt.MQTTMessage) -> None:
        if not msg.payload:
            return
        payload_str = msg.payload.decode("utf-8", errors="ignore")
        if msg.topic.startswith("unoq_gateway/validated/"):
            dev_id = msg.topic.split("/")[2]
            aws_topic = f"{self.aws_prefix}/telemetry/{dev_id}"
        elif msg.topic.startswith("unoq_gateway/alerts/"):
            dev_id = msg.topic.split("/")[2]
            aws_topic = f"{self.aws_prefix}/alerts/{dev_id}"
        elif msg.topic == "unoq_gateway/status/devices":
            aws_topic = f"{self.aws_prefix}/status/devices"
        else:
            return

        if self.mode != "active":
            return

        if self.aws_connected.is_set() and self._aws_client:
            info = self._aws_client.publish(aws_topic, payload=payload_str, qos=1)
            if info.rc == mqtt.MQTT_ERR_SUCCESS:
                return
        self.outbox.enqueue(aws_topic, payload_str)

    def _on_aws_connect(self, client: mqtt.Client, _ud: Any, _flags: Any, rc: Any, _props: Any) -> None:
        if rc != 0:
            self.aws_connected.clear()
            logger.warning("AWS IoT Core connect failed rc=%s", rc)
            return
        client.subscribe(f"{self.aws_prefix}/cmd/+", qos=1)
        self.aws_connected.set()
        logger.info("Connected to AWS IoT Core; subscribed to %s/cmd/+", self.aws_prefix)

    def _on_aws_disconnect(self, _client: mqtt.Client, _ud: Any, _flags: Any, rc: Any, _props: Any) -> None:
        self.aws_connected.clear()
        if not self._stop.is_set():
            logger.warning("Disconnected from AWS IoT Core (rc=%s); buffering uplink in SQLite outbox", rc)

    def _on_aws_message(self, _client: mqtt.Client, _ud: Any, msg: mqtt.MQTTMessage) -> None:
        parts = msg.topic.split("/")
        if len(parts) < 2:
            return
        device_id = parts[-1]
        try:
            body = json.loads(msg.payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return
        if not isinstance(body, dict):
            return
        try:
            with httpx.Client(timeout=4.0) as client:
                client.post(f"{self.gateway_http_url}/devices/{device_id}/cmd", json=body)
        except Exception as exc:
            logger.warning("Failed forwarding AWS downlink cmd for %s: %s", device_id, exc)

    def _flush_outbox_loop(self) -> None:
        while not self._stop.wait(3.0):
            if self.mode != "active" or not self.aws_connected.is_set() or not self._aws_client:
                continue
            batch = self.outbox.peek_batch(25)
            if not batch:
                continue
            sent_ids: list[int] = []
            for row_id, topic, payload in batch:
                info = self._aws_client.publish(topic, payload=payload, qos=1)
                if info.rc != mqtt.MQTT_ERR_SUCCESS:
                    break
                sent_ids.append(row_id)
            self.outbox.delete_ids(sent_ids)


def start_health_server(bridge: AwsBridgeService) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            if self.path != "/health":
                self.send_response(404)
                self.end_headers()
                return
            body = json.dumps(
                {
                    "status": "ok",
                    "mode": bridge.mode,
                    "local_mqtt": bridge.local_connected.is_set(),
                    "aws_connected": bridge.aws_connected.is_set(),
                    "outbox_pending": bridge.outbox.count(),
                }
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

    server = ThreadingHTTPServer(("0.0.0.0", 8095), Handler)
    threading.Thread(target=server.serve_forever, daemon=True, name="aws-health").start()
    return server


def main() -> int:
    bridge = AwsBridgeService()
    bridge.start()
    server = start_health_server(bridge)

    stop_event = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop_event.set())
    signal.signal(signal.SIGINT, lambda *_: stop_event.set())

    try:
        while not stop_event.wait(5.0):
            pass
    finally:
        bridge.stop()
        server.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
