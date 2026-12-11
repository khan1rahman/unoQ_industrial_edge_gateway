# UNO Q Stage 1 Automated Deployment Guide (Development-Only LAN Profile)

**Target platform:** Arduino UNO Q (Qualcomm MPU, Debian 13 ARM64)  
**Target checkout path:** `/home/arduino/unoq_edge_gateway`  
**Deployment branch:** `develop`  
**UNO Q LAN address:** `192.168.68.129`

> **IMPORTANT — UNO Q LAN + MOSQUITTO TLS + DYNAMIC SECURITY GATEKEEPER:**  
> This deployment exposes services on the **trusted local LAN (`192.168.68.129`)**:
> - **Mosquitto TLS & Dynamic Security:** Mosquitto enforces `allow_anonymous false` with `mosquitto_dynamic_security.so` and listens on `192.168.68.129:8883` (`tls01.conf`, `/mosquitto/unoq_mosquitto_certs`, `require_certificate false`). Unprovisioned sensor devices connect as `esp32_device_sensor` (restricted exclusively to `unoq_gateway/request/onboarding/` and `unoq_gateway/status/onboarding`).
> - **Python Gatekeeper (`unoq_gateway`):** Validates onboarding requests (`device_id`, `device_type`, `payload_schema`, `mac_id`, `factory_token`) against SQLite (`device_id_rules`, `payload_schemas`), records authenticated devices in `authenticated_devices` (and denied MACs in `denied_devices`, blocking them in Dynamic Security), provisions scoped per-device MQTT credentials/topics, monitors the 60s heartbeat watchdog + LWT, and forwards schema-validated sensor telemetry to `unoq_gateway/validated/<device_id>/telemetry` for Node-RED → InfluxDB.
> - **Node-RED & Dozzle:** Both UIs have **no application login** during this phase (`192.168.68.129:1880` and `192.168.68.129:8080`). Node-RED/Dozzle authentication and Apache reverse-proxy TLS **must** be added before untrusted-network use.
> - **InfluxDB Authentication:** InfluxDB 2.x retains its initialized admin username, password, and API token (`192.168.68.129:8086`).
> - **Network Boundary:** **Never** expose this stack to the public Internet, untrusted networks, or router port forwarding.

---

## 1. Service Addresses by Environment

### UNO Q LAN Service Addresses (`192.168.68.129`)

| Service | LAN Address | Container Port | URL / Endpoint |
|---|---|---:|---|
| Mosquitto MQTTS (TLS) | `192.168.68.129:8883` | `8883` | `mqtts://192.168.68.129:8883` |
| Mosquitto MQTT (loopback only) | `127.0.0.1:11883` | `1883` | `mqtt://127.0.0.1:11883` |
| InfluxDB 2.x | `192.168.68.129:8086` | `8086` | `http://192.168.68.129:8086` |
| Node-RED | `192.168.68.129:1880` | `1880` | `http://192.168.68.129:1880` |
| Dozzle | `192.168.68.129:8080` | `8080` | `http://192.168.68.129:8080` |
| Gateway Health | `192.168.68.129:8090` | `8090` | `http://192.168.68.129:8090/health` |

### Windows Local Development Service Addresses (`127.0.0.1`)

| Service | Windows Local Address | Container Port | URL / Endpoint |
|---|---|---:|---|
| Mosquitto MQTTS (TLS) | `127.0.0.1:18883` | `8883` | `mqtts://127.0.0.1:18883` |
| Mosquitto MQTT (plain) | `127.0.0.1:11883` | `1883` | `mqtt://127.0.0.1:11883` |
| InfluxDB 2.x | `127.0.0.1:18086` | `8086` | `http://127.0.0.1:18086` |
| Node-RED | `127.0.0.1:11880` | `1880` | `http://127.0.0.1:11880` |
| Dozzle | `127.0.0.1:18080` | `8080` | `http://127.0.0.1:18080` |
| Gateway Health | `127.0.0.1:18090` | `8090` | `http://127.0.0.1:18090/health` |

*(No Apache reverse proxy is used in this stage.)*

---

## 2. ESP32 MQTT TLS & Onboarding Configuration

`deploy_unoq.sh` generates:
- Local Mosquitto CA (`unoQ_docker/mosquitto/unoq_mosquitto_certs/ca.crt`) and SAN server cert (`192.168.68.129`, `127.0.0.1`, `mosquitto`, `localhost`).
- `secrets/esp32_onboarding.env` (`0600`, excluded from Git) containing `MQTT_ONBOARDING_USERNAME=esp32_device_sensor`, `MQTT_ONBOARDING_PASSWORD`, and `FACTORY_ONBOARDING_TOKEN`.
- `secrets/esp32_relay_onboarding.env` (`0600`, excluded from Git) containing `MQTT_ONBOARDING_USERNAME=esp32_device_relay`, `MQTT_ONBOARDING_PASSWORD`, and `FACTORY_ONBOARDING_TOKEN` (`FACTORY_ONBOARDING_TOKEN_RELAY`).
- `unoQ_docker/mosquitto/dynsec/dynamic-security.json` (`0600`, `1883:1883`, excluded from Git).

Retrieve the public `ca.crt` and onboarding secrets over SSH on UNO Q:
```bash
cat /home/arduino/unoq_edge_gateway/unoQ_docker/mosquitto/unoq_mosquitto_certs/ca.crt
cat /home/arduino/unoq_edge_gateway/secrets/esp32_onboarding.env
cat /home/arduino/unoq_edge_gateway/secrets/esp32_relay_onboarding.env
```

Onboarding & operational topic contract (`unoq_gateway`):
- **Onboarding request (device publishes):** `unoq_gateway/request/onboarding/`
  - Sensor (`sensor_v1`): `{"device_id":"sensor_<mac>","device_type":"sensor","payload_schema":"sensor_v1","mac_id":"<mac>","factory_token":"<sensor_token>"}`
  - 4-Channel Relay (`4ch_relay_module`): `{"device_id":"4ch_relay_v1_<mac>","device_type":"relay_module","payload_schema":"4ch_relay_module","mac_id":"<mac>","factory_token":"<relay_token>"}`
- **Onboarding status (device subscribes):** `unoq_gateway/status/onboarding` (returns per-device MQTT credentials + assigned `heartbeat`, `status`/`lwt`, `uplink`, `downlink` topics to persist in EEPROM/NVS)
- **Operational topics (defaults `zone01/subzone01/default`):**
  - Heartbeat: `unoq_gateway/<zone>/<subzone>/<location>/heartbeat/<device_type>/<device_id>`
  - Shared Persistent LWT / Status (all devices, `retain=true`, `qos=1`): `unoq_gateway/status/devices` with payload `{"device_id":"<device_id>","status":"online"}` or `{"device_id":"<device_id>","status":"offline"}`
  - Uplink (telemetry/status): `unoq_gateway/<zone>/<subzone>/<location>/telemetry/<device_type>/<device_id>`
    - Relay uplink payload: `{"device_id":"4ch_relay_v1_<mac>","device_type":"4ch_relay_module","device_location":"<loc>","timestamp":<epoch>,"relay_status":[1,0,1,0]}`
  - Downlink (cmd): `unoq_gateway/<zone>/<subzone>/<location>/cmd/<device_type>/<device_id>`
    - Relay downlink payload (also dispatchable via `POST /devices/<device_id>/cmd` on port `8090`): `{"relay1":"on"}` / `{"relay1":"off"}` (supports `relay1`..`relay4`, leaving other relays unchanged)
- **Validated Gatekeeper Output (Node-RED → InfluxDB):** `unoq_gateway/validated/<device_id>/telemetry`
- **Sensor-Fault Alerts (UI / Node-RED / future AWS IoT Core):** `unoq_gateway/alerts/<device_id>` (failed `-1` sensor readings are stripped and never routed to InfluxDB or SQLite; active failures are reflected as `sensor_status: "sensor_failure"` on `/devices` and will later forward to AWS IoT Core Rules Engine → Lambda)

---

## 3. Initial Deployment Procedure on UNO Q

1. Clone the private Git repository on the `develop` branch:
   ```bash
   git clone -b develop <PRIVATE_REPO_URL> /home/arduino/unoq_edge_gateway
   ```
2. Enter the repository:
   ```bash
   cd /home/arduino/unoq_edge_gateway
   ```
3. Confirm `192.168.68.129` is active on UNO Q and run the automated deployment script:
   ```bash
   bash scripts/deployment/deploy_unoq.sh
   ```

What `deploy_unoq.sh` automates:
- Validates Linux ARM64, Docker Engine, Docker Compose, user Docker access, Python 3, OpenSSL, `/` and `$HOME` capacity, and repository/Compose files without modifying Docker Engine, `/var/lib/docker`, host firewall rules, or Arduino App Lab directories.
- Runs `scripts/setup/prepare_docker_dirs.py --apply-chown` (via `sudo` if needed) to prepare the persistent directories (including `unoQ_docker/mosquitto/unoq_mosquitto_certs`) with exact container UID:GID ownership.
- Verifies that `192.168.68.129` is actually assigned to a local interface on UNO Q (stops immediately with a clear error if unavailable).
- Creates `unoQ_docker/compose/.env` from `.env.unoq.example` on first run (strong random InfluxDB credentials & token, `chmod 600`, never printed), or **safely migrates** an existing `.env` (moving plaintext Mosquitto to `127.0.0.1:11883` and enabling LAN TLS on `192.168.68.129:8883`) while preserving all existing InfluxDB credentials and tokens.
- Checks all host ports (`127.0.0.1:11883` and `192.168.68.129`: `8883`, `8086`, `1880`, `8080`, `8090`) for conflicts before starting containers.
- Generates and validates the local Mosquitto CA (`ca.crt`, `ca_private/ca.key`) and server certificate (`server.crt`, `server.key`) in `unoQ_docker/mosquitto/unoq_mosquitto_certs` on first TLS setup (preserving existing valid certificates on subsequent runs).
- Checks root free space (`>= 700 MB`) before each pinned ARM64 image pull and before building `unoq_gateway` (stops safely without pruning or deleting images if space drops below `700 MB`).
- Validates `compose.yaml`, builds `gateway`, recreates only affected project containers (`docker compose up -d --remove-orphans`, never `down -v`), waits for all 5 health checks, and runs TLS handshake/pub-sub smoke checks (`ca.crt` verified, untrusted rejected), InfluxDB/SQLite persistence checks, and internal + LAN Gateway `/health` checks.

---

## 4. Subsequent Update Procedure

```bash
cd /home/arduino/unoq_edge_gateway
bash scripts/deployment/update_unoq.sh
```

`update_unoq.sh`:
1. Verifies execution inside `/home/arduino/unoq_edge_gateway` on branch `develop`.
2. Refuses to proceed if any tracked or unignored local modifications exist.
3. Fetches and fast-forward pulls `origin/develop` (`--ff-only`; never commits or pushes).
4. Invokes `bash scripts/deployment/deploy_unoq.sh` to validate/preserve `.env` and persistent data, verify `192.168.68.129` and ports, and recreate only changed containers.

---

## 5. InfluxDB Credentials & Secure Retrieval

InfluxDB 2.x is initialized once on first startup using `INFLUXDB_INIT_*` in `unoQ_docker/compose/.env` (mode `0600`, excluded from Git). Existing credentials are preserved on repeat deployments, LAN migrations, and container recreations.

To inspect your InfluxDB admin credentials and token over an authenticated SSH session:
```bash
cd /home/arduino/unoq_edge_gateway
grep '^INFLUXDB_INIT_' unoQ_docker/compose/.env
```

---

## 6. Recovery and Rollback Procedures

- **Stop without data loss:** `cd /home/arduino/unoq_edge_gateway/unoQ_docker/compose && docker compose down` (never run `docker compose down -v` or `docker system prune`).
- **Missing `192.168.68.129` IP:** Confirm UNO Q Wi-Fi/Ethernet lease (`ip -4 addr show`) and ensure `192.168.68.129` is assigned before re-running `deploy_unoq.sh`.
- **Host port conflict (`8883`, `8086`, `1880`, `8080`, `8090`, `11883`):** Inspect `sudo ss -tulnp` to identify the conflicting native service or listener on UNO Q.
- **Low root disk space (`< 700 MB`):** Inspect `df -h /` and `docker system df`, clear non-essential logs/temp files outside Arduino App Lab, and re-run `bash scripts/deployment/deploy_unoq.sh`.
- **Code rollback:** Use `git checkout <KNOWN_GOOD_COMMIT_SHA> -- ...` (or temporary branch) and re-run `bash scripts/deployment/deploy_unoq.sh`; persistent data and `.env` remain untouched.
