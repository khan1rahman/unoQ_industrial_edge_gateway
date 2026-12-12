"""Onboarding and telemetry payload validation against SQLite rules and schemas."""

from __future__ import annotations

from dataclasses import dataclass
import hmac
import math
import re
from typing import Any

from app.device_manager.repository import GatewayDatabase


MAC_HEX_RE = re.compile(r"^[0-9a-f]{12}$")

ALLOWED_TELEMETRY_DEVICE_TYPES: dict[str, set[str]] = {
    "sensor": {"sensor"},
    "relay_module": {"relay_module", "4ch_relay_module"},
}


@dataclass(frozen=True)
class OnboardingValidationResult:
    """Outcome of validating an incoming device onboarding request."""

    ok: bool
    reason: str
    device_id: str | None = None
    mac_id: str | None = None
    device_type: str | None = None
    payload_schema: str | None = None


@dataclass(frozen=True)
class TelemetryValidationResult:
    """Outcome of validating a telemetry payload against its device schema."""

    ok: bool
    reason: str
    normalized: dict[str, Any] | None = None
    faulty_sensors: tuple[str, ...] = ()


def normalize_mac(raw_mac: Any) -> str | None:
    """Normalize MAC address (colon/hyphen/plain) to 12 lowercase hex chars, or None."""
    if not isinstance(raw_mac, str):
        return None
    cleaned = raw_mac.strip().lower().replace(":", "").replace("-", "").replace(".", "")
    return cleaned if MAC_HEX_RE.match(cleaned) else None


def validate_onboarding_request(
    payload: Any,
    repo: GatewayDatabase,
    factory_tokens_by_type: dict[str, str] | str,
) -> OnboardingValidationResult:
    """Validate onboarding request payload fields against SQLite rules and per-type factory token."""
    if not isinstance(payload, dict):
        return OnboardingValidationResult(ok=False, reason="payload_not_object")

    raw_mac = payload.get("mac_id")
    norm_mac = normalize_mac(raw_mac)
    raw_device_id = payload.get("device_id")
    raw_device_type = payload.get("device_type")
    raw_schema = payload.get("payload_schema")
    raw_token = payload.get("factory_token")

    device_id = raw_device_id.strip() if isinstance(raw_device_id, str) else None
    device_type = raw_device_type.strip() if isinstance(raw_device_type, str) else None
    payload_schema = raw_schema.strip() if isinstance(raw_schema, str) else None

    if norm_mac is None:
        return OnboardingValidationResult(
            ok=False,
            reason="invalid_mac_id",
            device_id=device_id,
            device_type=device_type,
            payload_schema=payload_schema,
        )

    if repo.is_mac_denied(norm_mac):
        return OnboardingValidationResult(
            ok=False,
            reason="mac_previously_denied",
            device_id=device_id,
            mac_id=norm_mac,
            device_type=device_type,
            payload_schema=payload_schema,
        )

    if not device_id or not device_type or not payload_schema or not isinstance(raw_token, str) or not raw_token:
        return OnboardingValidationResult(
            ok=False,
            reason="missing_required_fields",
            device_id=device_id,
            mac_id=norm_mac,
            device_type=device_type,
            payload_schema=payload_schema,
        )

    rule = repo.get_rule_by_type(device_type)
    if not rule:
        return OnboardingValidationResult(
            ok=False,
            reason="unsupported_device_type",
            device_id=device_id,
            mac_id=norm_mac,
            device_type=device_type,
            payload_schema=payload_schema,
        )

    if isinstance(factory_tokens_by_type, str):
        expected_token = factory_tokens_by_type
    else:
        expected_token = factory_tokens_by_type.get(device_type, "")

    if not expected_token or not hmac.compare_digest(raw_token, expected_token):
        return OnboardingValidationResult(
            ok=False,
            reason="invalid_factory_token",
            device_id=device_id,
            mac_id=norm_mac,
            device_type=device_type,
            payload_schema=payload_schema,
        )

    if not re.match(rule["id_regex"], device_id):
        return OnboardingValidationResult(
            ok=False,
            reason="invalid_device_id_format",
            device_id=device_id,
            mac_id=norm_mac,
            device_type=device_type,
            payload_schema=payload_schema,
        )

    id_prefix = rule.get("id_prefix") or f"{device_type}_"
    if device_id != f"{id_prefix}{norm_mac}":
        return OnboardingValidationResult(
            ok=False,
            reason="device_id_mac_mismatch",
            device_id=device_id,
            mac_id=norm_mac,
            device_type=device_type,
            payload_schema=payload_schema,
        )

    schema_row = repo.get_schema(payload_schema)
    if not schema_row or schema_row["device_type"] != device_type or payload_schema != rule["schema_name"]:
        return OnboardingValidationResult(
            ok=False,
            reason="unsupported_payload_schema",
            device_id=device_id,
            mac_id=norm_mac,
            device_type=device_type,
            payload_schema=payload_schema,
        )

    return OnboardingValidationResult(
        ok=True,
        reason="ok",
        device_id=device_id,
        mac_id=norm_mac,
        device_type=device_type,
        payload_schema=payload_schema,
    )


def _check_field_value(value: Any, spec: dict[str, Any]) -> bool:
    """Validate a single telemetry field value against its type and bounds spec."""
    ftype = spec.get("type")
    if ftype == "str":
        if not isinstance(value, str):
            return False
        return len(value.strip()) >= int(spec.get("min_len", 0))

    if ftype == "int":
        if isinstance(value, bool) or not isinstance(value, int):
            return False
        if "min" in spec and value < spec["min"]:
            return False
        if "max" in spec and value > spec["max"]:
            return False
        return True

    if ftype == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return False
        num = float(value)
        if not math.isfinite(num):
            return False
        if "min" in spec and num < float(spec["min"]):
            return False
        if "max" in spec and num > float(spec["max"]):
            return False
        return True

    if ftype == "bit_array":
        expected_len = int(spec.get("length", 4))
        if not isinstance(value, list) or len(value) != expected_len:
            return False
        return all(not isinstance(v, bool) and isinstance(v, int) and v in (0, 1) for v in value)

    return False


def _is_sensor_fault_sentinel(value: Any, spec: dict[str, Any]) -> bool:
    """Return True when a numeric sensor measurement carries the -1 fault sentinel."""
    if spec.get("type") != "number":
        return False
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return float(value) == -1.0


def validate_relay_command(payload: Any, expected_channels: int = 4) -> tuple[bool, str]:
    """Validate downlink relay command payload: {'relay1': 'on'|'off', ...}."""
    if not isinstance(payload, dict) or not payload:
        return False, "command_must_be_non_empty_object"
    allowed_keys = {f"relay{i}" for i in range(1, expected_channels + 1)}
    for key, val in payload.items():
        if key not in allowed_keys:
            return False, f"invalid_relay_key:{key}"
        if not isinstance(val, str) or val.strip().lower() not in ("on", "off"):
            return False, f"invalid_relay_state:{key}"
    return True, "ok"


def validate_modbus_command(payload: Any, expected_coils: int = 4) -> tuple[bool, str]:
    """Validate downlink Modbus command (legacy coil0/setpoint OR generic op/addr)."""
    if not isinstance(payload, dict) or not payload:
        return False, "command_must_be_non_empty_object"

    op = payload.get("op")
    if op is not None:
        if op not in ("read_holding", "read_input", "read_coils", "write_reg", "write_coil"):
            return False, f"invalid_modbus_op:{op}"
        addr = payload.get("addr")
        if isinstance(addr, bool) or not isinstance(addr, int) or addr < 0 or addr > 65535:
            return False, "invalid_modbus_addr"
        if op in ("read_holding", "read_input", "read_coils"):
            cnt = payload.get("count", 1)
            if isinstance(cnt, bool) or not isinstance(cnt, int) or cnt < 1 or cnt > 16:
                return False, "invalid_modbus_count"
        elif op == "write_reg":
            val = payload.get("value")
            if isinstance(val, bool) or not isinstance(val, int) or val < 0 or val > 65535:
                return False, "invalid_register_value"
        elif op == "write_coil":
            val = payload.get("value")
            if isinstance(val, bool) or not isinstance(val, int) or val not in (0, 1):
                return False, "invalid_coil_value"
        return True, "ok"

    coil_keys = {f"coil{i}" for i in range(expected_coils)}
    reg_keys = {"setpoint", "reg3"}
    for key, val in payload.items():
        if key in coil_keys:
            if not isinstance(val, str) or val.strip().lower() not in ("on", "off"):
                return False, f"invalid_coil_state:{key}"
        elif key in reg_keys:
            if isinstance(val, bool) or not isinstance(val, int) or val < 0 or val > 65535:
                return False, f"invalid_register_value:{key}"
        else:
            return False, f"invalid_modbus_key:{key}"
    return True, "ok"


def validate_telemetry_payload(
    payload: Any,
    expected_device: dict[str, Any],
    schema_row: dict[str, Any],
) -> TelemetryValidationResult:
    """Validate telemetry/status JSON against the authenticated device and schema definition."""
    if not isinstance(payload, dict):
        return TelemetryValidationResult(ok=False, reason="payload_not_object")

    required_fields: list[str] = schema_row.get("required_fields", [])
    missing = [f for f in required_fields if f not in payload]
    if missing:
        return TelemetryValidationResult(ok=False, reason=f"missing_fields:{','.join(missing)}")

    if payload.get("device_id") != expected_device["device_id"]:
        return TelemetryValidationResult(ok=False, reason="device_id_mismatch")

    exp_type = expected_device["device_type"]
    allowed_types = ALLOWED_TELEMETRY_DEVICE_TYPES.get(exp_type, {exp_type})
    if payload.get("device_type") not in allowed_types:
        return TelemetryValidationResult(ok=False, reason="device_type_mismatch")

    field_specs: dict[str, dict[str, Any]] = schema_row.get("field_specs", {})
    faulty_sensors: list[str] = []
    has_numeric_sensor_fields = any(spec.get("type") == "number" for spec in field_specs.values())
    valid_measurement_count = 0
    normalized: dict[str, Any] = {}

    for field_name, val in payload.items():
        spec = field_specs.get(field_name)
        if spec is None:
            normalized[field_name] = val
            continue
        if _is_sensor_fault_sentinel(val, spec):
            faulty_sensors.append(field_name)
            continue
        if not _check_field_value(val, spec):
            return TelemetryValidationResult(ok=False, reason=f"invalid_field:{field_name}")
        if spec.get("type") == "number":
            valid_measurement_count += 1
        elif spec.get("type") == "bit_array":
            for idx, state in enumerate(val, start=1):
                normalized[f"relay_{idx}"] = state
        normalized[field_name] = val

    if has_numeric_sensor_fields and valid_measurement_count == 0:
        return TelemetryValidationResult(
            ok=True,
            reason="all_sensors_faulty",
            normalized=None,
            faulty_sensors=tuple(faulty_sensors),
        )

    normalized["zone"] = expected_device["zone"]
    normalized["subzone"] = expected_device["subzone"]
    normalized["location"] = expected_device["location"]
    normalized["quality"] = "partial" if faulty_sensors else "ok"
    if faulty_sensors:
        normalized["faulty_sensors"] = list(faulty_sensors)
    return TelemetryValidationResult(
        ok=True,
        reason="ok",
        normalized=normalized,
        faulty_sensors=tuple(faulty_sensors),
    )
