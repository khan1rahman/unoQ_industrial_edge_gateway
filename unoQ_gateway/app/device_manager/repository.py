"""SQLite persistence for device rules, payload schemas, authenticated and denied devices."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any, Iterator


SENSOR_REQUIRED_FIELDS = (
    "device_id",
    "device_type",
    "device_location",
    "timestamp",
    "temperature",
    "humidity",
    "distance",
)

SENSOR_FIELD_SPECS: dict[str, dict[str, Any]] = {
    "device_id": {"type": "str", "min_len": 1},
    "device_type": {"type": "str", "min_len": 1},
    "device_location": {"type": "str", "min_len": 1},
    "timestamp": {"type": "int", "min": 0},
    "temperature": {"type": "number", "min": -100.0, "max": 200.0},
    "humidity": {"type": "number", "min": 0.0, "max": 100.0},
    "distance": {"type": "number", "min": 0.0, "max": 100000.0},
}

RELAY_4CH_REQUIRED_FIELDS = (
    "device_id",
    "device_type",
    "device_location",
    "timestamp",
    "relay_status",
)

RELAY_4CH_FIELD_SPECS: dict[str, dict[str, Any]] = {
    "device_id": {"type": "str", "min_len": 1},
    "device_type": {"type": "str", "min_len": 1},
    "device_location": {"type": "str", "min_len": 1},
    "timestamp": {"type": "int", "min": 0},
    "relay_status": {"type": "bit_array", "length": 4},
}


def utc_now_iso() -> str:
    """Return current UTC ISO-8601 timestamp string."""
    return datetime.now(timezone.utc).isoformat()


class GatewayDatabase:
    """Thread-safe SQLite repository backing onboarding, validation, and heartbeat state."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            with conn:
                yield conn
        finally:
            conn.close()

    def initialize(self, default_zone: str, default_subzone: str, default_location: str) -> None:
        """Create schema tables and seed sensor & 4ch_relay_module rules/schemas and defaults."""
        now = utc_now_iso()
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS gateway_metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS device_id_rules (
                    rule_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT UNIQUE NOT NULL,
                    device_type TEXT UNIQUE NOT NULL,
                    id_prefix TEXT NOT NULL DEFAULT '',
                    id_regex TEXT NOT NULL,
                    schema_name TEXT NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    created_utc TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS payload_schemas (
                    schema_name TEXT PRIMARY KEY,
                    device_type TEXT NOT NULL,
                    required_fields_json TEXT NOT NULL,
                    field_specs_json TEXT NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    created_utc TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS gateway_defaults (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_utc TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS authenticated_devices (
                    device_id TEXT PRIMARY KEY,
                    mac_id TEXT UNIQUE NOT NULL,
                    device_type TEXT NOT NULL,
                    payload_schema TEXT NOT NULL,
                    zone TEXT NOT NULL,
                    subzone TEXT NOT NULL,
                    location TEXT NOT NULL,
                    heartbeat_topic TEXT NOT NULL,
                    status_topic TEXT NOT NULL,
                    uplink_topic TEXT NOT NULL,
                    downlink_topic TEXT NOT NULL,
                    validated_topic TEXT NOT NULL,
                    connection_status TEXT NOT NULL DEFAULT 'offline',
                    last_heartbeat_utc TEXT,
                    last_telemetry_utc TEXT,
                    last_online_utc TEXT,
                    last_offline_utc TEXT,
                    failure_status TEXT NOT NULL DEFAULT 'ok',
                    failed_sensors_json TEXT NOT NULL DEFAULT '[]',
                    last_failure_utc TEXT,
                    last_failure_reason TEXT,
                    authenticated_at_utc TEXT NOT NULL,
                    updated_utc TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS denied_devices (
                    mac_id TEXT PRIMARY KEY,
                    device_id TEXT,
                    device_type TEXT,
                    reason TEXT NOT NULL,
                    attempt_count INTEGER NOT NULL DEFAULT 1,
                    first_denied_utc TEXT NOT NULL,
                    last_denied_utc TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS validation_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL,
                    device_id TEXT,
                    mac_id TEXT,
                    detail TEXT NOT NULL,
                    created_utc TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS pending_onboarding (
                    device_id TEXT PRIMARY KEY,
                    mac_id TEXT NOT NULL,
                    device_type TEXT NOT NULL,
                    payload_schema TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    assigned_zone TEXT,
                    assigned_subzone TEXT,
                    assigned_location TEXT,
                    requested_utc TEXT NOT NULL,
                    reviewed_utc TEXT
                );

                CREATE TABLE IF NOT EXISTS relay_channels (
                    device_id TEXT NOT NULL,
                    channel_key TEXT NOT NULL,
                    channel_name TEXT NOT NULL DEFAULT '',
                    timer_mode TEXT NOT NULL DEFAULT 'none',
                    cyclic_on_min INTEGER NOT NULL DEFAULT 5,
                    cyclic_off_min INTEGER NOT NULL DEFAULT 5,
                    acyclic_on_hhmm TEXT NOT NULL DEFAULT '08:00',
                    acyclic_off_hhmm TEXT NOT NULL DEFAULT '18:00',
                    enabled INTEGER NOT NULL DEFAULT 0,
                    last_state TEXT NOT NULL DEFAULT 'off',
                    last_toggle_utc TEXT,
                    updated_utc TEXT NOT NULL,
                    PRIMARY KEY (device_id, channel_key)
                );

                CREATE TABLE IF NOT EXISTS relay_automation (
                    rule_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    rule_name TEXT NOT NULL DEFAULT '',
                    enabled INTEGER NOT NULL DEFAULT 1,
                    trigger_device_id TEXT NOT NULL,
                    trigger_metric TEXT NOT NULL,
                    operator TEXT NOT NULL DEFAULT '>',
                    threshold REAL NOT NULL,
                    target_device_id TEXT NOT NULL,
                    target_channel TEXT NOT NULL,
                    action TEXT NOT NULL DEFAULT 'on',
                    last_triggered_utc TEXT,
                    created_utc TEXT NOT NULL,
                    updated_utc TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS gateway_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_utc TEXT NOT NULL
                );
                """
            )

            # Safe migration for existing DBs created before id_prefix column existed
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(device_id_rules)").fetchall()}
            if "id_prefix" not in cols:
                conn.execute("ALTER TABLE device_id_rules ADD COLUMN id_prefix TEXT NOT NULL DEFAULT ''")
                conn.execute("UPDATE device_id_rules SET id_prefix = 'sensor_' WHERE device_type = 'sensor'")

            dev_cols = {r["name"] for r in conn.execute("PRAGMA table_info(authenticated_devices)").fetchall()}
            for col_name, col_def in (
                ("last_online_utc", "TEXT"),
                ("last_offline_utc", "TEXT"),
                ("failure_status", "TEXT NOT NULL DEFAULT 'ok'"),
                ("failed_sensors_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("last_failure_utc", "TEXT"),
                ("last_failure_reason", "TEXT"),
            ):
                if col_name not in dev_cols:
                    conn.execute(f"ALTER TABLE authenticated_devices ADD COLUMN {col_name} {col_def}")

            conn.execute(
                """
                INSERT INTO gateway_metadata (key, value)
                VALUES ('last_placeholder_start_utc', ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (now,),
            )

            conn.execute(
                """
                INSERT OR IGNORE INTO payload_schemas
                    (schema_name, device_type, required_fields_json, field_specs_json, enabled, created_utc)
                VALUES (?, ?, ?, ?, 1, ?)
                """,
                (
                    "sensor_v1",
                    "sensor",
                    json.dumps(list(SENSOR_REQUIRED_FIELDS)),
                    json.dumps(SENSOR_FIELD_SPECS),
                    now,
                ),
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO payload_schemas
                    (schema_name, device_type, required_fields_json, field_specs_json, enabled, created_utc)
                VALUES (?, ?, ?, ?, 1, ?)
                """,
                (
                    "4ch_relay_module",
                    "relay_module",
                    json.dumps(list(RELAY_4CH_REQUIRED_FIELDS)),
                    json.dumps(RELAY_4CH_FIELD_SPECS),
                    now,
                ),
            )

            conn.execute(
                """
                INSERT OR IGNORE INTO device_id_rules
                    (name, device_type, id_prefix, id_regex, schema_name, enabled, created_utc)
                VALUES (?, ?, ?, ?, ?, 1, ?)
                """,
                ("esp32_sensor_mac", "sensor", "sensor_", r"^sensor_[0-9a-f]{12}$", "sensor_v1", now),
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO device_id_rules
                    (name, device_type, id_prefix, id_regex, schema_name, enabled, created_utc)
                VALUES (?, ?, ?, ?, ?, 1, ?)
                """,
                (
                    "esp_4ch_relay_mac",
                    "relay_module",
                    "4ch_relay_v1_",
                    r"^4ch_relay_v1_[0-9a-f]{12}$",
                    "4ch_relay_module",
                    now,
                ),
            )

            for k, v in (("zone", default_zone), ("subzone", default_subzone), ("location", default_location)):
                conn.execute(
                    "INSERT OR IGNORE INTO gateway_defaults (key, value, updated_utc) VALUES (?, ?, ?)",
                    (k, v, now),
                )
            conn.commit()

    def get_defaults(self) -> dict[str, str]:
        """Return configured zone, subzone, and location defaults."""
        with self._connect() as conn:
            rows = conn.execute("SELECT key, value FROM gateway_defaults").fetchall()
        defaults = {r["key"]: r["value"] for r in rows}
        return {
            "zone": defaults.get("zone", "zone01"),
            "subzone": defaults.get("subzone", "subzone01"),
            "location": defaults.get("location", "default"),
        }

    def get_rule_by_type(self, device_type: str) -> dict[str, Any] | None:
        """Fetch an enabled device_id rule for the given device_type."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM device_id_rules WHERE device_type = ? AND enabled = 1",
                (device_type,),
            ).fetchone()
        return dict(row) if row else None

    def get_schema(self, schema_name: str) -> dict[str, Any] | None:
        """Fetch an enabled payload schema definition."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM payload_schemas WHERE schema_name = ? AND enabled = 1",
                (schema_name,),
            ).fetchone()
        if not row:
            return None
        result = dict(row)
        result["required_fields"] = json.loads(result["required_fields_json"])
        result["field_specs"] = json.loads(result["field_specs_json"])
        return result

    def is_mac_denied(self, mac_id: str) -> bool:
        """Return True if the normalized MAC address is in denied_devices."""
        with self._connect() as conn:
            row = conn.execute("SELECT 1 FROM denied_devices WHERE mac_id = ?", (mac_id,)).fetchone()
        return row is not None

    def record_denied_device(
        self,
        mac_id: str,
        device_id: str | None,
        device_type: str | None,
        reason: str,
    ) -> None:
        """Insert or increment an unauthorized device entry in denied_devices."""
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO denied_devices
                    (mac_id, device_id, device_type, reason, attempt_count, first_denied_utc, last_denied_utc)
                VALUES (?, ?, ?, ?, 1, ?, ?)
                ON CONFLICT(mac_id) DO UPDATE SET
                    device_id = COALESCE(excluded.device_id, denied_devices.device_id),
                    device_type = COALESCE(excluded.device_type, denied_devices.device_type),
                    reason = excluded.reason,
                    attempt_count = denied_devices.attempt_count + 1,
                    last_denied_utc = excluded.last_denied_utc
                """,
                (mac_id, device_id, device_type, reason, now, now),
            )
            conn.commit()

    def get_authenticated_device(self, device_id: str) -> dict[str, Any] | None:
        """Return authenticated device row or None."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM authenticated_devices WHERE device_id = ?",
                (device_id,),
            ).fetchone()
        return dict(row) if row else None

    def upsert_authenticated_device(
        self,
        *,
        device_id: str,
        mac_id: str,
        device_type: str,
        payload_schema: str,
        zone: str,
        subzone: str,
        location: str,
        heartbeat_topic: str,
        status_topic: str,
        uplink_topic: str,
        downlink_topic: str,
        validated_topic: str,
    ) -> dict[str, Any]:
        """Store or refresh an authenticated device and its assigned operational topics."""
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO authenticated_devices (
                    device_id, mac_id, device_type, payload_schema,
                    zone, subzone, location,
                    heartbeat_topic, status_topic, uplink_topic, downlink_topic, validated_topic,
                    connection_status, last_heartbeat_utc, authenticated_at_utc, updated_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'online', ?, ?, ?)
                ON CONFLICT(device_id) DO UPDATE SET
                    mac_id = excluded.mac_id,
                    device_type = excluded.device_type,
                    payload_schema = excluded.payload_schema,
                    zone = excluded.zone,
                    subzone = excluded.subzone,
                    location = excluded.location,
                    heartbeat_topic = excluded.heartbeat_topic,
                    status_topic = excluded.status_topic,
                    uplink_topic = excluded.uplink_topic,
                    downlink_topic = excluded.downlink_topic,
                    validated_topic = excluded.validated_topic,
                    updated_utc = excluded.updated_utc
                """,
                (
                    device_id,
                    mac_id,
                    device_type,
                    payload_schema,
                    zone,
                    subzone,
                    location,
                    heartbeat_topic,
                    status_topic,
                    uplink_topic,
                    downlink_topic,
                    validated_topic,
                    now,
                    now,
                    now,
                ),
            )
            conn.commit()
        row = self.get_authenticated_device(device_id)
        assert row is not None
        return row

    def mark_heartbeat(self, device_id: str, now_utc: str | None = None) -> tuple[bool, dict[str, Any] | None]:
        """Update last_heartbeat_utc and mark device online; return (became_online, device_row)."""
        now = now_utc or utc_now_iso()
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM authenticated_devices WHERE device_id = ?",
                (device_id,),
            ).fetchone()
            if not existing:
                return False, None
            became_online = existing["connection_status"] != "online"
            conn.execute(
                """
                UPDATE authenticated_devices
                SET connection_status = 'online',
                    last_heartbeat_utc = ?,
                    last_online_utc = CASE WHEN connection_status != 'online' OR last_online_utc IS NULL THEN ? ELSE last_online_utc END,
                    failure_status = CASE WHEN failure_status = 'device_offline' THEN 'ok' ELSE failure_status END,
                    updated_utc = ?
                WHERE device_id = ?
                """,
                (now, now, now, device_id),
            )
            conn.commit()
            updated = conn.execute(
                "SELECT * FROM authenticated_devices WHERE device_id = ?",
                (device_id,),
            ).fetchone()
        return became_online, dict(updated) if updated else None

    def mark_telemetry(self, device_id: str, now_utc: str | None = None) -> None:
        """Record latest telemetry timestamp for an authenticated device."""
        now = now_utc or utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                "UPDATE authenticated_devices SET last_telemetry_utc = ?, updated_utc = ? WHERE device_id = ?",
                (now, now, device_id),
            )
            conn.commit()

    def mark_status(self, device_id: str, status: str, now_utc: str | None = None) -> None:
        """Update connection_status (online/offline) and LWT transition timestamps."""
        now = now_utc or utc_now_iso()
        with self._connect() as conn:
            if status == "online":
                conn.execute(
                    """
                    UPDATE authenticated_devices
                    SET connection_status = 'online',
                        last_online_utc = ?,
                        failure_status = CASE WHEN failure_status = 'device_offline' THEN 'ok' ELSE failure_status END,
                        updated_utc = ?
                    WHERE device_id = ?
                    """,
                    (now, now, device_id),
                )
            elif status == "offline":
                conn.execute(
                    """
                    UPDATE authenticated_devices
                    SET connection_status = 'offline',
                        last_offline_utc = ?,
                        failure_status = CASE WHEN failure_status = 'ok' THEN 'device_offline' ELSE failure_status END,
                        last_failure_utc = ?,
                        last_failure_reason = COALESCE(last_failure_reason, 'lwt_offline'),
                        updated_utc = ?
                    WHERE device_id = ?
                    """,
                    (now, now, now, device_id),
                )
            else:
                conn.execute(
                    "UPDATE authenticated_devices SET connection_status = ?, updated_utc = ? WHERE device_id = ?",
                    (status, now, device_id),
                )
            conn.commit()

    def find_stale_online_devices(self, cutoff_utc: str) -> list[dict[str, Any]]:
        """Return online devices whose last_heartbeat_utc is older than cutoff_utc."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM authenticated_devices
                WHERE connection_status = 'online'
                  AND (last_heartbeat_utc IS NULL OR last_heartbeat_utc < ?)
                """,
                (cutoff_utc,),
            ).fetchall()
        return [dict(r) for r in rows]

    def deny_authenticated_device(self, device_id: str, reason: str) -> dict[str, Any] | None:
        """Move an authenticated device into denied_devices and remove its operational approval."""
        dev = self.get_authenticated_device(device_id)
        if not dev:
            return None
        self.record_denied_device(
            mac_id=dev["mac_id"],
            device_id=dev["device_id"],
            device_type=dev["device_type"],
            reason=reason,
        )
        with self._connect() as conn:
            conn.execute("DELETE FROM authenticated_devices WHERE device_id = ?", (device_id,))
            conn.commit()
        return dev

    def list_authenticated_devices(self) -> list[dict[str, Any]]:
        """Return all authenticated devices."""
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM authenticated_devices ORDER BY authenticated_at_utc DESC").fetchall()
        return [dict(r) for r in rows]

    def list_denied_devices(self) -> list[dict[str, Any]]:
        """Return all denied devices."""
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM denied_devices ORDER BY last_denied_utc DESC").fetchall()
        return [dict(r) for r in rows]

    def list_denied_device_ids(self) -> list[str]:
        """Return non-empty device_ids associated with denied_devices."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT device_id FROM denied_devices WHERE device_id IS NOT NULL AND device_id != ''"
            ).fetchall()
        return [str(r["device_id"]) for r in rows]

    def record_event(self, event_type: str, device_id: str | None, mac_id: str | None, detail: str) -> None:
        """Append a bounded diagnostic validation event."""
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO validation_events (event_type, device_id, mac_id, detail, created_utc)
                VALUES (?, ?, ?, ?, ?)
                """,
                (event_type, device_id, mac_id, detail, now),
            )
            conn.execute(
                """
                DELETE FROM validation_events
                WHERE event_id NOT IN (
                    SELECT event_id FROM validation_events ORDER BY event_id DESC LIMIT 500
                )
                """
            )
            conn.commit()

    def get_counts(self) -> dict[str, int]:
        """Return counts of authenticated and denied devices."""
        with self._connect() as conn:
            auth_cnt = conn.execute("SELECT COUNT(*) FROM authenticated_devices").fetchone()[0]
            online_cnt = conn.execute(
                "SELECT COUNT(*) FROM authenticated_devices WHERE connection_status = 'online'"
            ).fetchone()[0]
            denied_cnt = conn.execute("SELECT COUNT(*) FROM denied_devices").fetchone()[0]
        return {
            "authenticated_devices": int(auth_cnt),
            "online_devices": int(online_cnt),
            "denied_devices": int(denied_cnt),
        }

    def record_nodered_event(
        self,
        device_id: str,
        event_type: str,
        status: str = "",
        failed_sensors: list[str] | None = None,
        reason: str = "",
    ) -> dict[str, Any]:
        """Persist LWT online/offline or sensor/device failure events reported by Node-RED."""
        now = utc_now_iso()
        sensors_list = [str(s) for s in (failed_sensors or []) if s]
        with self._connect() as conn:
            dev = conn.execute(
                "SELECT device_id, mac_id FROM authenticated_devices WHERE device_id = ?",
                (device_id,),
            ).fetchone()
            mac_id = dev["mac_id"] if dev else None

            if dev:
                if event_type == "lwt":
                    norm_status = status.strip().lower()
                    if norm_status == "online":
                        conn.execute(
                            """
                            UPDATE authenticated_devices
                            SET connection_status = 'online',
                                last_online_utc = ?,
                                failure_status = CASE WHEN failure_status = 'device_offline' THEN 'ok' ELSE failure_status END,
                                updated_utc = ?
                            WHERE device_id = ?
                            """,
                            (now, now, device_id),
                        )
                    elif norm_status == "offline":
                        conn.execute(
                            """
                            UPDATE authenticated_devices
                            SET connection_status = 'offline',
                                last_offline_utc = ?,
                                failure_status = CASE WHEN failure_status = 'ok' THEN 'device_offline' ELSE failure_status END,
                                last_failure_utc = ?,
                                last_failure_reason = COALESCE(NULLIF(last_failure_reason, ''), ?),
                                updated_utc = ?
                            WHERE device_id = ?
                            """,
                            (now, now, reason or "lwt_offline", now, device_id),
                        )
                elif event_type in ("sensor_failure", "device_failure"):
                    conn.execute(
                        """
                        UPDATE authenticated_devices
                        SET failure_status = ?,
                            failed_sensors_json = ?,
                            last_failure_utc = ?,
                            last_failure_reason = ?,
                            updated_utc = ?
                        WHERE device_id = ?
                        """,
                        (event_type, json.dumps(sensors_list), now, reason or event_type, now, device_id),
                    )
                elif event_type == "failure_cleared":
                    conn.execute(
                        """
                        UPDATE authenticated_devices
                        SET failure_status = 'ok',
                            failed_sensors_json = '[]',
                            last_failure_reason = NULL,
                            updated_utc = ?
                        WHERE device_id = ?
                        """,
                        (now, device_id),
                    )

            detail = json.dumps(
                {"status": status, "failed_sensors": sensors_list, "reason": reason},
                separators=(",", ":"),
            )
            conn.execute(
                """
                INSERT INTO validation_events (event_type, device_id, mac_id, detail, created_utc)
                VALUES (?, ?, ?, ?, ?)
                """,
                (f"nodered_{event_type}", device_id, mac_id, detail, now),
            )
            conn.commit()
        return {"status": "recorded", "device_id": device_id, "event_type": event_type, "timestamp_utc": now}

    def upsert_pending_onboarding(
        self,
        device_id: str,
        mac_id: str,
        device_type: str,
        payload_schema: str,
    ) -> dict[str, Any]:
        """Insert or refresh a validated onboarding request awaiting UI approval."""
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO pending_onboarding
                    (device_id, mac_id, device_type, payload_schema, status, requested_utc)
                VALUES (?, ?, ?, ?, 'pending', ?)
                ON CONFLICT(device_id) DO UPDATE SET
                    mac_id = excluded.mac_id,
                    device_type = excluded.device_type,
                    payload_schema = excluded.payload_schema,
                    status = CASE WHEN pending_onboarding.status = 'approved' THEN 'approved' ELSE 'pending' END,
                    requested_utc = excluded.requested_utc
                """,
                (device_id, mac_id, device_type, payload_schema, now),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM pending_onboarding WHERE device_id = ?",
                (device_id,),
            ).fetchone()
        assert row is not None
        return dict(row)

    def get_pending_onboarding(self, device_id: str) -> dict[str, Any] | None:
        """Fetch a pending_onboarding row by device_id."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM pending_onboarding WHERE device_id = ?",
                (device_id,),
            ).fetchone()
        return dict(row) if row else None

    def list_pending_onboarding(self) -> list[dict[str, Any]]:
        """List all pending onboarding requests awaiting UI approval."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM pending_onboarding WHERE status = 'pending' ORDER BY requested_utc DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def resolve_pending_onboarding(
        self,
        device_id: str,
        status: str,
        zone: str | None = None,
        subzone: str | None = None,
        location: str | None = None,
    ) -> dict[str, Any] | None:
        """Mark a pending onboarding request as approved or rejected."""
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE pending_onboarding
                SET status = ?,
                    assigned_zone = COALESCE(?, assigned_zone),
                    assigned_subzone = COALESCE(?, assigned_subzone),
                    assigned_location = COALESCE(?, assigned_location),
                    reviewed_utc = ?
                WHERE device_id = ?
                """,
                (status, zone, subzone, location, now, device_id),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM pending_onboarding WHERE device_id = ?",
                (device_id,),
            ).fetchone()
        return dict(row) if row else None
