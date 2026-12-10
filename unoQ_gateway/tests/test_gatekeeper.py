"""Unit tests for UNO Q Edge Gateway validation, SQLite repository, and Dynsec ACLs."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.data_normalizer.validator import (  # noqa: E402
    normalize_mac,
    validate_onboarding_request,
    validate_telemetry_payload,
)
from app.device_manager.repository import GatewayDatabase  # noqa: E402
from app.protocol_manager.dynsec_client import build_device_role_acls  # noqa: E402


class TestGatewayGatekeeper(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test_gateway.db"
        self.repo = GatewayDatabase(self.db_path)
        self.repo.initialize("zone01", "subzone01", "default")
        self.factory_token = "factory_secret_123456"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_normalize_mac(self) -> None:
        self.assertEqual(normalize_mac("AA:BB:CC:DD:EE:FF"), "aabbccddeeff")
        self.assertEqual(normalize_mac("aa-bb-cc-dd-ee-ff"), "aabbccddeeff")
        self.assertEqual(normalize_mac("001122334455"), "001122334455")
        self.assertIsNone(normalize_mac("not_a_mac"))
        self.assertIsNone(normalize_mac("12345"))

    def test_onboarding_valid_sensor(self) -> None:
        payload = {
            "device_id": "sensor_aabbccddeeff",
            "device_type": "sensor",
            "payload_schema": "sensor_v1",
            "mac_id": "AA:BB:CC:DD:EE:FF",
            "factory_token": self.factory_token,
        }
        res = validate_onboarding_request(payload, self.repo, self.factory_token)
        self.assertTrue(res.ok, res.reason)
        self.assertEqual(res.mac_id, "aabbccddeeff")
        self.assertEqual(res.device_id, "sensor_aabbccddeeff")

    def test_onboarding_rejects_bad_token_and_mac_mismatch(self) -> None:
        bad_token = {
            "device_id": "sensor_aabbccddeeff",
            "device_type": "sensor",
            "payload_schema": "sensor_v1",
            "mac_id": "aabbccddeeff",
            "factory_token": "wrong",
        }
        r1 = validate_onboarding_request(bad_token, self.repo, self.factory_token)
        self.assertFalse(r1.ok)
        self.assertEqual(r1.reason, "invalid_factory_token")

        mismatch = {
            "device_id": "sensor_112233445566",
            "device_type": "sensor",
            "payload_schema": "sensor_v1",
            "mac_id": "aabbccddeeff",
            "factory_token": self.factory_token,
        }
        r2 = validate_onboarding_request(mismatch, self.repo, self.factory_token)
        self.assertFalse(r2.ok)
        self.assertEqual(r2.reason, "device_id_mac_mismatch")

    def test_onboarding_rejects_unsupported_type_and_denied_mac(self) -> None:
        unsupported = {
            "device_id": "relay_aabbccddeeff",
            "device_type": "relay",
            "payload_schema": "relay_v1",
            "mac_id": "aabbccddeeff",
            "factory_token": self.factory_token,
        }
        r1 = validate_onboarding_request(unsupported, self.repo, self.factory_token)
        self.assertFalse(r1.ok)
        self.assertEqual(r1.reason, "unsupported_device_type")

        self.repo.record_denied_device("aabbccddeeff", "sensor_aabbccddeeff", "sensor", "invalid_factory_token")
        retry_valid = {
            "device_id": "sensor_aabbccddeeff",
            "device_type": "sensor",
            "payload_schema": "sensor_v1",
            "mac_id": "aabbccddeeff",
            "factory_token": self.factory_token,
        }
        r2 = validate_onboarding_request(retry_valid, self.repo, self.factory_token)
        self.assertFalse(r2.ok)
        self.assertEqual(r2.reason, "mac_previously_denied")

    def test_telemetry_validation_and_bounds(self) -> None:
        dev = self.repo.upsert_authenticated_device(
            device_id="sensor_aabbccddeeff",
            mac_id="aabbccddeeff",
            device_type="sensor",
            payload_schema="sensor_v1",
            zone="zone01",
            subzone="subzone01",
            location="default",
            heartbeat_topic="unoq_gateway/zone01/subzone01/default/heartbeat/sensor/sensor_aabbccddeeff",
            status_topic="unoq_gateway/zone01/subzone01/default/status/sensor/sensor_aabbccddeeff",
            uplink_topic="unoq_gateway/zone01/subzone01/default/telemetry/sensor/sensor_aabbccddeeff",
            downlink_topic="unoq_gateway/zone01/subzone01/default/cmd/sensor/sensor_aabbccddeeff",
            validated_topic="unoq_gateway/validated/sensor_aabbccddeeff/telemetry",
        )
        schema = self.repo.get_schema("sensor_v1")
        assert schema is not None

        valid = {
            "device_id": "sensor_aabbccddeeff",
            "device_type": "sensor",
            "device_location": "default",
            "timestamp": 1796921486,
            "temperature": 26.5,
            "humidity": 55,
            "distance": 120,
        }
        ok_res = validate_telemetry_payload(valid, dev, schema)
        self.assertTrue(ok_res.ok, ok_res.reason)
        assert ok_res.normalized is not None
        self.assertEqual(ok_res.normalized["zone"], "zone01")

        bad_bool = dict(valid, temperature=True)
        self.assertFalse(validate_telemetry_payload(bad_bool, dev, schema).ok)

        bad_humidity = dict(valid, humidity=150)
        self.assertFalse(validate_telemetry_payload(bad_humidity, dev, schema).ok)

        missing_field = dict(valid)
        del missing_field["distance"]
        self.assertFalse(validate_telemetry_payload(missing_field, dev, schema).ok)

        all_faulty = dict(valid, temperature=-1, humidity=-1, distance=-1)
        all_res = validate_telemetry_payload(all_faulty, dev, schema)
        self.assertTrue(all_res.ok)
        self.assertIsNone(all_res.normalized)
        self.assertEqual(set(all_res.faulty_sensors), {"temperature", "humidity", "distance"})

        partial_faulty = dict(valid, distance=-1)
        part_res = validate_telemetry_payload(partial_faulty, dev, schema)
        self.assertTrue(part_res.ok)
        assert part_res.normalized is not None
        self.assertNotIn("distance", part_res.normalized)
        self.assertEqual(part_res.normalized["temperature"], 26.5)
        self.assertEqual(part_res.normalized["quality"], "partial")
        self.assertEqual(part_res.faulty_sensors, ("distance",))

    def test_heartbeat_watchdog_stale_detection_and_revoke(self) -> None:
        self.repo.upsert_authenticated_device(
            device_id="sensor_001122334455",
            mac_id="001122334455",
            device_type="sensor",
            payload_schema="sensor_v1",
            zone="zone01",
            subzone="subzone01",
            location="default",
            heartbeat_topic="unoq_gateway/zone01/subzone01/default/heartbeat/sensor/sensor_001122334455",
            status_topic="unoq_gateway/zone01/subzone01/default/status/sensor/sensor_001122334455",
            uplink_topic="unoq_gateway/zone01/subzone01/default/telemetry/sensor/sensor_001122334455",
            downlink_topic="unoq_gateway/zone01/subzone01/default/cmd/sensor/sensor_001122334455",
            validated_topic="unoq_gateway/validated/sensor_001122334455/telemetry",
        )
        old_ts = (datetime.now(timezone.utc) - timedelta(seconds=120)).isoformat()
        self.repo.mark_heartbeat("sensor_001122334455", now_utc=old_ts)

        cutoff = (datetime.now(timezone.utc) - timedelta(seconds=60)).isoformat()
        stale = self.repo.find_stale_online_devices(cutoff)
        self.assertEqual(len(stale), 1)
        self.assertEqual(stale[0]["device_id"], "sensor_001122334455")

        removed = self.repo.deny_authenticated_device("sensor_001122334455", "revoked_test")
        self.assertIsNotNone(removed)
        self.assertIsNone(self.repo.get_authenticated_device("sensor_001122334455"))
        self.assertTrue(self.repo.is_mac_denied("001122334455"))

    def test_dynsec_acls(self) -> None:
        acls = build_device_role_acls(
            heartbeat_topic="unoq_gateway/z/s/l/heartbeat/sensor/s1",
            status_topic="unoq_gateway/z/s/l/status/sensor/s1",
            uplink_topic="unoq_gateway/z/s/l/telemetry/sensor/s1",
            downlink_topic="unoq_gateway/z/s/l/cmd/sensor/s1",
        )
        pairs = {(a["acltype"], a["topic"], a["allow"]) for a in acls}
        self.assertIn(("publishClientSend", "unoq_gateway/z/s/l/telemetry/sensor/s1", True), pairs)
        self.assertIn(("publishClientSend", "unoq_gateway/z/s/l/heartbeat/sensor/s1", True), pairs)
        self.assertIn(("publishClientSend", "unoq_gateway/z/s/l/status/sensor/s1", True), pairs)
        self.assertIn(("subscribeLiteral", "unoq_gateway/z/s/l/cmd/sensor/s1", True), pairs)


if __name__ == "__main__":
    unittest.main()
