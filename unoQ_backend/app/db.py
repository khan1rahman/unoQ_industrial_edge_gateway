"""SQLite data access layer for the UNO Q FastAPI Backend."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any, Iterator


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class BackendDatabase:
    """Thread-safe SQLite repository reading/updating gateway.db tables."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        try:
            yield conn
        finally:
            conn.close()

    def ensure_ui_tables(self) -> None:
        """Ensure UI-specific tables exist even if gateway initializes concurrently."""
        with self.connect() as conn:
            conn.executescript(
                """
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

                CREATE TABLE IF NOT EXISTS modbus_registers (
                    device_id TEXT NOT NULL,
                    reg_type TEXT NOT NULL,
                    addr INTEGER NOT NULL,
                    label TEXT NOT NULL DEFAULT '',
                    last_value INTEGER,
                    updated_utc TEXT NOT NULL,
                    PRIMARY KEY (device_id, reg_type, addr)
                );
                """
            )
            conn.commit()

    def list_devices(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM authenticated_devices ORDER BY device_type, device_id"
            ).fetchall()
        return [dict(r) for r in rows]

    def get_device(self, device_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM authenticated_devices WHERE device_id = ?",
                (device_id,),
            ).fetchone()
        return dict(row) if row else None

    def update_device_location(
        self, device_id: str, zone: str, subzone: str, location: str
    ) -> dict[str, Any] | None:
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE authenticated_devices
                SET zone = ?, subzone = ?, location = ?, updated_utc = ?
                WHERE device_id = ?
                """,
                (zone.strip() or "zone01", subzone.strip() or "subzone01", location.strip() or "default", now, device_id),
            )
            conn.commit()
        return self.get_device(device_id)

    def get_relay_channels(self, device_id: str, channel_keys: list[str]) -> list[dict[str, Any]]:
        now = utc_now_iso()
        with self.connect() as conn:
            existing = {
                r["channel_key"]: dict(r)
                for r in conn.execute(
                    "SELECT * FROM relay_channels WHERE device_id = ?", (device_id,)
                ).fetchall()
            }
            for idx, key in enumerate(channel_keys, start=1):
                if key not in existing:
                    default_name = f"Channel {idx}"
                    conn.execute(
                        """
                        INSERT INTO relay_channels (device_id, channel_key, channel_name, updated_utc)
                        VALUES (?, ?, ?, ?)
                        """,
                        (device_id, key, default_name, now),
                    )
            conn.commit()
            rows = conn.execute(
                "SELECT * FROM relay_channels WHERE device_id = ? ORDER BY channel_key",
                (device_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def list_all_timer_channels(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM relay_channels WHERE enabled = 1 AND timer_mode IN ('cyclic', 'acyclic')"
            ).fetchall()
        return [dict(r) for r in rows]

    def upsert_relay_channel(
        self,
        device_id: str,
        channel_key: str,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO relay_channels (
                    device_id, channel_key, channel_name, timer_mode,
                    cyclic_on_min, cyclic_off_min, acyclic_on_hhmm, acyclic_off_hhmm,
                    enabled, updated_utc
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(device_id, channel_key) DO UPDATE SET
                    channel_name = COALESCE(excluded.channel_name, relay_channels.channel_name),
                    timer_mode = excluded.timer_mode,
                    cyclic_on_min = excluded.cyclic_on_min,
                    cyclic_off_min = excluded.cyclic_off_min,
                    acyclic_on_hhmm = excluded.acyclic_on_hhmm,
                    acyclic_off_hhmm = excluded.acyclic_off_hhmm,
                    enabled = excluded.enabled,
                    updated_utc = excluded.updated_utc
                """,
                (
                    device_id,
                    channel_key,
                    str(data.get("channel_name", channel_key)),
                    str(data.get("timer_mode", "none")),
                    max(1, int(data.get("cyclic_on_min", 5))),
                    max(1, int(data.get("cyclic_off_min", 5))),
                    str(data.get("acyclic_on_hhmm", "08:00")),
                    str(data.get("acyclic_off_hhmm", "18:00")),
                    1 if data.get("enabled") else 0,
                    now,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM relay_channels WHERE device_id = ? AND channel_key = ?",
                (device_id, channel_key),
            ).fetchone()
        assert row is not None
        return dict(row)

    def mark_channel_state(self, device_id: str, channel_key: str, state: str) -> None:
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO relay_channels (device_id, channel_key, channel_name, last_state, last_toggle_utc, updated_utc)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(device_id, channel_key) DO UPDATE SET
                    last_state = excluded.last_state,
                    last_toggle_utc = excluded.last_toggle_utc,
                    updated_utc = excluded.updated_utc
                """,
                (device_id, channel_key, channel_key, state, now, now),
            )
            conn.commit()

    def list_automation_rules(self, enabled_only: bool = False) -> list[dict[str, Any]]:
        sql = "SELECT * FROM relay_automation"
        if enabled_only:
            sql += " WHERE enabled = 1"
        sql += " ORDER BY rule_id DESC"
        with self.connect() as conn:
            rows = conn.execute(sql).fetchall()
        return [dict(r) for r in rows]

    def create_automation_rule(self, data: dict[str, Any]) -> dict[str, Any]:
        now = utc_now_iso()
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO relay_automation (
                    rule_name, enabled, trigger_device_id, trigger_metric, operator,
                    threshold, target_device_id, target_channel, action, created_utc, updated_utc
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(data.get("rule_name", "")),
                    1 if data.get("enabled", True) else 0,
                    str(data["trigger_device_id"]),
                    str(data["trigger_metric"]),
                    str(data.get("operator", ">")),
                    float(data["threshold"]),
                    str(data["target_device_id"]),
                    str(data["target_channel"]),
                    str(data.get("action", "on")).lower(),
                    now,
                    now,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM relay_automation WHERE rule_id = ?", (cur.lastrowid,)
            ).fetchone()
        assert row is not None
        return dict(row)

    def update_automation_rule(self, rule_id: int, data: dict[str, Any]) -> dict[str, Any] | None:
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE relay_automation
                SET rule_name = ?, enabled = ?, trigger_device_id = ?, trigger_metric = ?,
                    operator = ?, threshold = ?, target_device_id = ?, target_channel = ?,
                    action = ?, updated_utc = ?
                WHERE rule_id = ?
                """,
                (
                    str(data.get("rule_name", "")),
                    1 if data.get("enabled", True) else 0,
                    str(data["trigger_device_id"]),
                    str(data["trigger_metric"]),
                    str(data.get("operator", ">")),
                    float(data["threshold"]),
                    str(data["target_device_id"]),
                    str(data["target_channel"]),
                    str(data.get("action", "on")).lower(),
                    now,
                    rule_id,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM relay_automation WHERE rule_id = ?", (rule_id,)
            ).fetchone()
        return dict(row) if row else None

    def mark_rule_triggered(self, rule_id: int) -> None:
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                "UPDATE relay_automation SET last_triggered_utc = ?, updated_utc = ? WHERE rule_id = ?",
                (now, now, rule_id),
            )
            conn.commit()

    def delete_automation_rule(self, rule_id: int) -> bool:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM relay_automation WHERE rule_id = ?", (rule_id,))
            conn.commit()
        return cur.rowcount > 0

    def list_recent_events(self, limit: int = 50) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM validation_events ORDER BY event_id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def get_settings_group(self, prefix: str) -> dict[str, str]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT key, value FROM gateway_settings WHERE key LIKE ?", (f"{prefix}%",)
            ).fetchall()
        return {r["key"][len(prefix) :]: r["value"] for r in rows}

    def set_settings_group(self, prefix: str, values: dict[str, Any]) -> None:
        now = utc_now_iso()
        with self.connect() as conn:
            for k, v in values.items():
                conn.execute(
                    """
                    INSERT INTO gateway_settings (key, value, updated_utc)
                    VALUES (?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_utc = excluded.updated_utc
                    """,
                    (f"{prefix}{k}", json.dumps(v) if isinstance(v, (dict, list)) else str(v), now),
                )
            conn.commit()

    def list_modbus_registers(self, device_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM modbus_registers WHERE device_id = ? ORDER BY reg_type, addr",
                (device_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def upsert_modbus_register(
        self,
        device_id: str,
        reg_type: str,
        addr: int,
        label: str,
        last_value: int | None = None,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO modbus_registers (device_id, reg_type, addr, label, last_value, updated_utc)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(device_id, reg_type, addr) DO UPDATE SET
                    label = CASE WHEN excluded.label != '' THEN excluded.label ELSE modbus_registers.label END,
                    last_value = COALESCE(excluded.last_value, modbus_registers.last_value),
                    updated_utc = excluded.updated_utc
                """,
                (device_id, reg_type, addr, label.strip(), last_value, now),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM modbus_registers WHERE device_id = ? AND reg_type = ? AND addr = ?",
                (device_id, reg_type, addr),
            ).fetchone()
        assert row is not None
        return dict(row)

    def delete_modbus_register(self, device_id: str, reg_type: str, addr: int) -> bool:
        with self.connect() as conn:
            cur = conn.execute(
                "DELETE FROM modbus_registers WHERE device_id = ? AND reg_type = ? AND addr = ?",
                (device_id, reg_type, addr),
            )
            conn.commit()
        return cur.rowcount > 0
