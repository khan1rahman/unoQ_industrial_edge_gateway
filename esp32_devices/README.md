# ESP32 Sample Firmware for UNO Q Industrial Edge Gateway

This directory contains production-tested PlatformIO firmware for the three field-device types integrated with the UNO Q Edge Gateway:

| Folder | Device Type | Transport | Description |
| --- | --- | --- | --- |
| `esp32_mqtt_device/device01` | `sensor` (`sensor_v1`) | MQTT over TLS (`8883`) | DHT11 + ultrasonic telemetry, heartbeat, LWT, NVS credential persistence, factory onboarding |
| `esp32_mqtt_device/device02` | `relay_module` (`4ch_relay_module`) | MQTT over TLS (`8883`) | 4-channel smart relay module with per-relay JSON commands (`{"relay1": "on"}`), status uplink, heartbeat, LWT |
| `esp32_mqtt_device/device03` | `modbus_rtu` (`modbus_slave_v1`) | Modbus RTU (`9600 8N1`) | ESP32 Modbus RTU slave wired to UNO Q STM32 `Serial1` (`D0`/`D1`) exposing holding registers, input registers, and coils |

## Provisioning `device01` & `device02` from a Fresh UNO Q

1. Deploy the UNO Q gateway stack (`bash scripts/deployment/deploy_unoq.sh`).
2. Copy `include/credentials.h.example` to `include/credentials.h` in `device01/` or `device02/` (already gitignored).
3. Set your Wi-Fi SSID/password and UNO Q LAN IP in `include/credentials.h`, and fill `MQTT_ONBOARDING_PASSWORD` + `FACTORY_ONBOARDING_TOKEN` from UNO Q:
   - Sensor: `/home/arduino/unoq_edge_gateway/secrets/esp32_onboarding.env`
   - 4-CH Relay: `/home/arduino/unoq_edge_gateway/secrets/esp32_relay_onboarding.env`
4. Replace `MQTT_ROOT_CA` in `include/certs.h` with the UNO Q Mosquitto CA certificate from `/home/arduino/unoq_edge_gateway/unoQ_docker/mosquitto/unoq_mosquitto_certs/ca.crt` (also downloadable from the Web UI under **System & Cloud -> ESP32 Provisioning & Firmware Paths**).
5. Build and flash with PlatformIO (`pio run -t upload`), then approve the device in the UNO Q Web UI onboarding popup.
