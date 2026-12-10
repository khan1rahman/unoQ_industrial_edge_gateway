# UNO Q Edge Gateway — Docker Deployment Foundation (Development-Only)

> **Development-only LAN + Mosquitto TLS configuration:** This Stage 1 deployment is configured for trusted-LAN connectivity testing on Arduino UNO Q (`192.168.68.129`). InfluxDB 2.x retains its locally generated admin credentials and token, and **Mosquitto exposes server-authenticated TLS on `192.168.68.129:8883`** via `tls01.conf` and `/mosquitto/unoq_mosquitto_certs` (`ca.crt`, `require_certificate false`). Mosquitto MQTT user/password + ACLs, Node-RED login, and Dozzle login will be added in a later security stage before production or untrusted-network access.

Target platform: Arduino UNO Q (Debian 13 ARM64, checkout path: `/home/arduino/unoq_edge_gateway`, branch: `develop`).

---

## 1. Service Bindings (UNO Q LAN vs Windows Local)

| Service | Image | UNO Q LAN Binding (`unoQ`) | Windows Local Binding | Auth Status (Dev Phase) |
|---|---|---|---|---|
| `mosquitto` | `eclipse-mosquitto:2.0.22` | `192.168.68.129:8883 -> 8883` (TLS), `127.0.0.1:11883 -> 1883` | `127.0.0.1:18883 -> 8883` (TLS), `127.0.0.1:11883 -> 1883` | Server-only TLS (`ca.crt`), `allow_anonymous false`, Dynamic Security ACLs |
| `influxdb` | `influxdb:2.7.12-alpine` | `192.168.68.129:8086 -> 8086` | `127.0.0.1:18086 -> 8086` | Auto-generated admin credentials & token |
| `node_red` | `nodered/node-red:4.0.9` | `192.168.68.129:1880 -> 1880` | `127.0.0.1:11880 -> 1880` | Disabled in initial dev (added later) |
| `dozzle` | `amir20/dozzle:v8.14.12` | `192.168.68.129:8080 -> 8080` | `127.0.0.1:18080 -> 8080` | Disabled in initial dev (added later) |
| `gateway` | `unoq-edge-gateway:0.1.0-dev` | `192.168.68.129:8090 -> 8090` | `127.0.0.1:18090 -> 8090` | `/health` HTTP endpoint (`0.0.0.0:8090` in container) |

Environment templates:
- Windows local loopback template: [unoQ_docker/compose/.env.example](compose/.env.example)
- UNO Q LAN deployment template: [unoQ_docker/compose/.env.unoq.example](compose/.env.unoq.example)

All services communicate internally over the Docker bridge network `unoq_edge_internal` (`mosquitto`, `influxdb`, `node_red`, `gateway`).

---

## 2. Quickstart on UNO Q (Debian 13 ARM64)

### Initial Deployment

```bash
git clone -b develop <PRIVATE_REPO_URL> /home/arduino/unoq_edge_gateway
cd /home/arduino/unoq_edge_gateway
bash scripts/deployment/deploy_unoq.sh
```

### Subsequent Updates

```bash
cd /home/arduino/unoq_edge_gateway
bash scripts/deployment/update_unoq.sh
```

See [docs/deployment/unoq_deployment.md](../docs/deployment/unoq_deployment.md) for UNO Q LAN URLs, ESP32 MQTT configuration, security disclosures, and recovery/rollback procedures.

---

## 3. UNO Q Host Constraints & Safety Checks

- **LAN IP & port conflict validation:** `deploy_unoq.sh` verifies `192.168.68.129` is actually assigned to the UNO Q host and checks all 5 requested ports (`1883`, `8086`, `1880`, `8080`, `8090`) for conflicts before starting containers. Host firewall rules are not modified automatically.
- **Arduino App Lab isolation:** Do not modify `/home/arduino/Arduino` or `/home/arduino/ArduinoApps`, and preserve Docker's default `/var/lib/docker` root directory.
- **Limited root filesystem:** `deploy_unoq.sh` checks that root free space is at least **700 MB** before every image pull/build and stops safely without pruning or deleting existing images if space falls below 700 MB. All services use bounded `json-file` log rotation (`10m` × `3` files) and InfluxDB defaults to a `30d` retention window.

---

## 4. Persistent Data Locations (Project Bind Mounts)

| Service | Host Directory (relative to repo root) | Container Mount | Linux UID:GID | Stored Data |
|---|---|---|---|---|
| `mosquitto` | `unoQ_docker/mosquitto/data` | `/mosquitto/data` | `1883:1883` | MQTT persistence database (`mosquitto.db`) |
| `mosquitto` | `unoQ_docker/mosquitto/log` | `/mosquitto/log` | `1883:1883` | Broker log directory (stdout logging enabled) |
| `mosquitto` | `unoQ_docker/mosquitto/unoq_mosquitto_certs` | `/mosquitto/unoq_mosquitto_certs` (`ro`) | `1883:1883` | Generated `ca.crt`, `server.crt`, `server.key` (ignored by Git) |
| `mosquitto` | `unoQ_docker/mosquitto/dynsec` | `/mosquitto/dynsec` (`rw`) | `1883:1883` | Mosquitto Dynamic Security `dynamic-security.json` (ignored by Git) |
| `influxdb` | `unoQ_docker/influxdb/data` | `/var/lib/influxdb2` | `1000:1000` | InfluxDB 2.x time-series engine and buckets |
| `influxdb` | `unoQ_docker/influxdb/config` | `/etc/influxdb2` | `1000:1000` | InfluxDB runtime configuration (`influx-configs`) |
| `node_red` | `unoQ_docker/node_red/data` | `/data` | `1000:1000` | Node-RED `settings.js`, flows, and runtime state |
| `dozzle` | `unoQ_docker/dozzle/data` | `/data` | `0:0` | Dozzle UI preferences |
| `gateway` | `unoQ_gateway/data` | `/var/lib/unoq_gateway` | `10001:10001` | Gateway embedded SQLite database (`gateway.db`) |
