"""Configuration settings for the UNO Q FastAPI Backend."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path


@dataclass(frozen=True)
class BackendSettings:
    sqlite_db_path: Path
    gateway_http_url: str
    influxdb_url: str
    influxdb_org: str
    influxdb_token: str
    mqtt_host: str
    mqtt_port: int
    mqtt_username: str
    mqtt_password: str
    cors_origins: list[str]


def load_settings() -> BackendSettings:
    origins_raw = os.getenv("BACKEND_CORS_ORIGINS", "*")
    origins = [o.strip() for o in origins_raw.split(",") if o.strip()] or ["*"]
    return BackendSettings(
        sqlite_db_path=Path(os.getenv("SQLITE_DB_PATH", "/var/lib/unoq_gateway/gateway.db")),
        gateway_http_url=os.getenv("GATEWAY_HTTP_URL", "http://gateway:8090").rstrip("/"),
        influxdb_url=os.getenv("INFLUXDB_URL", "http://influxdb:8086").rstrip("/"),
        influxdb_org=os.getenv("INFLUXDB_INIT_ORG", "unoq_edge"),
        influxdb_token=os.getenv("INFLUXDB_INIT_ADMIN_TOKEN", ""),
        mqtt_host=os.getenv("MQTT_BROKER_HOST", "mosquitto"),
        mqtt_port=int(os.getenv("MQTT_BROKER_PORT", "1883")),
        mqtt_username=os.getenv("MQTT_BROKER_USERNAME", ""),
        mqtt_password=os.getenv("MQTT_BROKER_PASSWORD", ""),
        cors_origins=origins,
    )
