"""Onboarding and telemetry payload validation against SQLite rules and schemas."""

from __future__ import annotations

from dataclasses import dataclass
import hmac
import math
import re
from typing import Any

from app.device_manager.repository import GatewayDatabase


MAC_HEX_RE = re.compile(r"^[0-9a-f]{12}$")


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


def normalize_mac(raw_mac: Any) -> str | None:
    """Normalize MAC address (colon/hyphen/plain) to 12 lowercase hex chars, or None."""
    if not isinstance(raw_mac, str):
        return None
    cleaned = raw_mac.strip().lower().replace(":", "").replace("-", "").replace(".", "")
    return cleaned if MAC_HEX_RE.match(cleaned) else None


def validate_onboarding_request(
    payload: Any,
    repo: GatewayDatabase,
    expected_factory_token: str,
) -> OnboardingValidationResult:
    """Validate onboarding request payload fields against SQLite rules and factory token."""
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

    if not expected_factory_token or not hmac.compare_digest(raw_token, expected_factory_token):
        return OnboardingValidationResult(
            ok=False,
            reason="invalid_factory_token",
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

    if not re.match(rule["id_regex"], device_id):
        return OnboardingValidationResult(
            ok=False,
            reason="invalid_device_id_format",
            device_id=device_id,
            mac_id=norm_mac,
            device_type=device_type,
            payload_schema=payload_schema,
        )

    if device_id != f"{device_type}_{norm_mac}":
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

    return False


def validate_telemetry_payload(
    payload: Any,
    expected_device: dict[str, Any],
    schema_row: dict[str, Any],
) -> TelemetryValidationResult:
    """Validate telemetry JSON against the authenticated device and schema definition."""
    if not isinstance(payload, dict):
        return TelemetryValidationResult(ok=False, reason="payload_not_object")

    required_fields: list[str] = schema_row.get("required_fields", [])
    missing = [f for f in required_fields if f not in payload]
    if missing:
        return TelemetryValidationResult(ok=False, reason=f"missing_fields:{','.join(missing)}")

    if payload.get("device_id") != expected_device["device_id"]:
        return TelemetryValidationResult(ok=False, reason="device_id_mismatch")
    if payload.get("device_type") != expected_device["device_type"]:
        return TelemetryValidationResult(ok=False, reason="device_type_mismatch")

    field_specs: dict[str, dict[str, Any]] = schema_row.get("field_specs", {})
    for field_name, spec in field_specs.items():
        if field_name not in payload:
            continue
        if not _check_field_value(payload[field_name], spec):
            return TelemetryValidationResult(ok=False, reason=f"invalid_field:{field_name}")

    normalized = dict(payload)
    normalized["zone"] = expected_device["zone"]
    normalized["subzone"] = expected_device["subzone"]
    normalized["location"] = expected_device["location"]
    return TelemetryValidationResult(ok=True, reason="ok", normalized=normalized)
