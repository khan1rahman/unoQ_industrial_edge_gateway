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
    validate_modbus_command,
    validate_onboarding_request,
    validate_relay_command,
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
            status_topic="unoq_gateway/status/devices",
            uplink_topic="unoq_gateway/z/s/l/telemetry/sensor/s1",
            downlink_topic="unoq_gateway/z/s/l/cmd/sensor/s1",
        )
        pairs = {(a["acltype"], a["topic"], a["allow"]) for a in acls}
        self.assertIn(("publishClientSend", "unoq_gateway/z/s/l/telemetry/sensor/s1", True), pairs)
        self.assertIn(("publishClientSend", "unoq_gateway/z/s/l/heartbeat/sensor/s1", True), pairs)
        self.assertIn(("publishClientSend", "unoq_gateway/status/devices", True), pairs)
        self.assertIn(("subscribeLiteral", "unoq_gateway/z/s/l/cmd/sensor/s1", True), pairs)

    def test_relay_onboarding_distinct_token(self) -> None:
        tokens = {"sensor": "sensor_secret", "relay_module": "relay_secret"}
        ok_res = validate_onboarding_request(
            {
                "device_id": "4ch_relay_v1_aabbccddeeff",
                "device_type": "relay_module",
                "payload_schema": "4ch_relay_module",
                "mac_id": "aa:bb:cc:dd:ee:ff",
                "factory_token": "relay_secret",
            },
            self.repo,
            factory_tokens_by_type=tokens,
        )
        self.assertTrue(ok_res.ok, ok_res.reason)
        self.assertEqual(ok_res.device_id, "4ch_relay_v1_aabbccddeeff")
        self.assertEqual(ok_res.device_type, "relay_module")
        self.assertEqual(ok_res.payload_schema, "4ch_relay_module")

        # Sensor factory token must NOT onboard a relay_module
        cross_res = validate_onboarding_request(
            {
                "device_id": "4ch_relay_v1_112233445566",
                "device_type": "relay_module",
                "payload_schema": "4ch_relay_module",
                "mac_id": "11:22:33:44:55:66",
                "factory_token": "sensor_secret",
            },
            self.repo,
            factory_tokens_by_type=tokens,
        )
        self.assertFalse(cross_res.ok)
        self.assertEqual(cross_res.reason, "invalid_factory_token")

    def test_relay_uplink_and_downlink_validation(self) -> None:
        dev = self.repo.upsert_authenticated_device(
            device_id="4ch_relay_v1_aabbccddeeff",
            mac_id="aabbccddeeff",
            device_type="relay_module",
            payload_schema="4ch_relay_module",
            zone="zone01",
            subzone="subzone01",
            location="default",
            heartbeat_topic="unoq_gateway/zone01/subzone01/default/heartbeat/relay_module/4ch_relay_v1_aabbccddeeff",
            status_topic="unoq_gateway/status/devices",
            uplink_topic="unoq_gateway/zone01/subzone01/default/telemetry/relay_module/4ch_relay_v1_aabbccddeeff",
            downlink_topic="unoq_gateway/zone01/subzone01/default/cmd/relay_module/4ch_relay_v1_aabbccddeeff",
            validated_topic="unoq_gateway/validated/4ch_relay_v1_aabbccddeeff/telemetry",
        )
        schema = self.repo.get_schema("4ch_relay_module")
        assert schema is not None

        ok_res = validate_telemetry_payload(
            {
                "device_id": "4ch_relay_v1_aabbccddeeff",
                "device_type": "4ch_relay_module",
                "device_location": "panel_a",
                "timestamp": 1796937034,
                "relay_status": [1, 0, 1, 0],
            },
            dev,
            schema,
        )
        self.assertTrue(ok_res.ok, ok_res.reason)
        assert ok_res.normalized is not None
        self.assertEqual(ok_res.normalized["relay_status"], [1, 0, 1, 0])
        self.assertEqual(ok_res.normalized["relay_1"], 1)
        self.assertEqual(ok_res.normalized["relay_2"], 0)
        self.assertEqual(ok_res.normalized["relay_3"], 1)
        self.assertEqual(ok_res.normalized["relay_4"], 0)

        bad_res = validate_telemetry_payload(
            {
                "device_id": "4ch_relay_v1_aabbccddeeff",
                "device_type": "4ch_relay_module",
                "device_location": "panel_a",
                "timestamp": 1796937034,
                "relay_status": [1, 0, 2, 0],
            },
            dev,
            schema,
        )
        self.assertFalse(bad_res.ok)

        cmd_ok1, cmd_reason1 = validate_relay_command({"relay1": "on"})
        self.assertTrue(cmd_ok1, cmd_reason1)

        cmd_ok2, cmd_reason2 = validate_relay_command({"relay2": "off", "relay4": "on"})
        self.assertTrue(cmd_ok2, cmd_reason2)

        for bad_cmd in ({}, {"relay5": "on"}, {"relay1": "toggle"}, {"relays": [1, 0, 1, 0]}):
            cmd_bad, _ = validate_relay_command(bad_cmd)
            self.assertFalse(cmd_bad)

    def test_modbus_command_validation(self) -> None:
        self.assertTrue(validate_modbus_command({"coil0": "on"})[0])
        self.assertTrue(validate_modbus_command({"coil2": "off", "setpoint": 42})[0])
        self.assertTrue(validate_modbus_command({"reg3": 100})[0])
        self.assertTrue(validate_modbus_command({"op": "read_holding", "addr": 300, "count": 4})[0])
        self.assertTrue(validate_modbus_command({"op": "write_reg", "addr": 8192, "value": 5000})[0])
        self.assertTrue(validate_modbus_command({"op": "write_coil", "addr": 12, "value": 1})[0])
        for bad in (
            {},
            {"coil5": "on"},
            {"coil0": "toggle"},
            {"setpoint": -1},
            {"setpoint": 70000},
            {"op": "read_holding", "addr": 70000, "count": 1},
            {"op": "read_holding", "addr": 10, "count": 32},
        ):
            self.assertFalse(validate_modbus_command(bad)[0])

    def test_nodered_event_updates_lwt_and_failure_columns(self) -> None:
        self.repo.upsert_authenticated_device(
            device_id="sensor_aabbccddeeff",
            mac_id="aabbccddeeff",
            device_type="sensor",
            payload_schema="sensor_v1",
            zone="zone01",
            subzone="subzone01",
            location="default",
            heartbeat_topic="unoq_gateway/zone01/subzone01/default/heartbeat/sensor/sensor_aabbccddeeff",
            status_topic="unoq_gateway/status/devices",
            uplink_topic="unoq_gateway/zone01/subzone01/default/telemetry/sensor/sensor_aabbccddeeff",
            downlink_topic="unoq_gateway/zone01/subzone01/default/cmd/sensor/sensor_aabbccddeeff",
            validated_topic="unoq_gateway/validated/sensor_aabbccddeeff/telemetry",
        )
        self.repo.record_nodered_event("sensor_aabbccddeeff", "lwt", status="online", reason="lwt_online")
        dev1 = self.repo.get_authenticated_device("sensor_aabbccddeeff")
        assert dev1 is not None
        self.assertEqual(dev1["connection_status"], "online")
        self.assertIsNotNone(dev1["last_online_utc"])

        self.repo.record_nodered_event(
            "sensor_aabbccddeeff",
            "sensor_failure",
            status="sensor_failure",
            failed_sensors=["distance"],
            reason="partial_sensor_fault:distance",
        )
        dev2 = self.repo.get_authenticated_device("sensor_aabbccddeeff")
        assert dev2 is not None
        self.assertEqual(dev2["failure_status"], "sensor_failure")
        self.assertEqual(dev2["failed_sensors_json"], '["distance"]')
        self.assertIsNotNone(dev2["last_failure_utc"])

        self.repo.record_nodered_event("sensor_aabbccddeeff", "lwt", status="offline", reason="lwt_offline")
        dev3 = self.repo.get_authenticated_device("sensor_aabbccddeeff")
        assert dev3 is not None
        self.assertEqual(dev3["connection_status"], "offline")
        self.assertIsNotNone(dev3["last_offline_utc"])


if __name__ == "__main__":
    unittest.main()
