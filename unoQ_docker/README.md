# UNO Q Edge Gateway — Docker Deployment Foundation (Development-Only)

> **Development-only configuration:** This Stage 1 deployment is configured strictly for **initial local development** with loopback-only (`127.0.0.1`) host bindings. InfluxDB 2.x uses automatically generated admin credentials and token, while **Mosquitto (`allow_anonymous true`), Node-RED, and Dozzle run without application-level authentication**. Authentication, Mosquitto ACLs, and TLS will be implemented in a later security stage before any service is exposed on the LAN (`0.0.0.0` or UNO Q Wi-Fi IP).

Target platform: Arduino UNO Q (Debian 13 ARM64, checkout path: `/home/arduino/unoq_edge_gateway`, branch: `develop`).

---

## 1. Services (Development-Only Stage 1)

| Service | Image | Purpose | Host Binding | Initial Dev Auth Status |
|---|---|---|---|---|
| `mosquitto` | `eclipse-mosquitto:2.0.22` | Local MQTT broker for development testing. | `127.0.0.1:11883 -> 1883` | `allow_anonymous true` (auth/ACLs/TLS in later security stage) |
| `influxdb` | `influxdb:2.7.12-alpine` | InfluxDB 2.x time-series database (`30d` retention). | `127.0.0.1:18086 -> 8086` | Auto-generated admin user + password + token in `.env` |
| `node_red` | `nodered/node-red:4.0.9` | Local flow automation and prototyping UI. | `127.0.0.1:11880 -> 1880` | Disabled in initial dev (enabled in later security stage) |
| `dozzle` | `amir20/dozzle:v8.14.12` | Lightweight read-only container log monitor. | `127.0.0.1:18080 -> 8080` | Disabled in initial dev (enabled in later security stage) |
| `gateway` | `unoq-edge-gateway:0.1.0-dev` | Python edge gateway application placeholder. | None (internal network only) | Internal Docker network only |

All services communicate over the internal Docker bridge network `unoq_edge_internal` using service DNS names (`mosquitto`, `influxdb`, `node_red`, `gateway`).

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

See [docs/deployment/unoq_deployment.md](../docs/deployment/unoq_deployment.md) for the complete deployment, credential retrieval, security roadmap, and recovery/rollback guide.

---

## 3. UNO Q Host Constraints & Port Safety

- **Loopback-only exposure:** Host bindings use `127.0.0.1` and offset ports (`11883`, `18086`, `11880`, `18080`) so this stack never exposes unauthenticated development services to the LAN or conflicts with native services.
- **Arduino App Lab isolation:** Do not modify `/home/arduino/Arduino` or `/home/arduino/ArduinoApps`, and preserve Docker's default `/var/lib/docker` root directory.
- **Limited root filesystem:** `deploy_unoq.sh` checks that root free space is at least **700 MB** before every image pull/build and stops safely without pruning or deleting existing images if space falls below 700 MB. All services use bounded `json-file` log rotation (`10m` × `3` files) and InfluxDB defaults to a `30d` retention window.

---

## 4. Persistent Data Locations (Project Bind Mounts)

Configuration templates remain tracked in Git (`unoQ_docker/mosquitto/config/mosquitto.conf`, `unoQ_gateway/config/`, `unoQ_gateway/app/`). Runtime state and `.env` reside in repository-relative locations excluded by `.gitignore`:

| Service | Host Directory (relative to repo root) | Container Mount | Linux UID:GID | Stored Data |
|---|---|---|---|---|
| `mosquitto` | `unoQ_docker/mosquitto/data` | `/mosquitto/data` | `1883:1883` | MQTT persistence database (`mosquitto.db`) |
| `mosquitto` | `unoQ_docker/mosquitto/log` | `/mosquitto/log` | `1883:1883` | Broker log directory (stdout logging enabled) |
| `influxdb` | `unoQ_docker/influxdb/data` | `/var/lib/influxdb2` | `1000:1000` | InfluxDB 2.x time-series engine and buckets |
| `influxdb` | `unoQ_docker/influxdb/config` | `/etc/influxdb2` | `1000:1000` | InfluxDB runtime configuration (`influx-configs`) |
| `node_red` | `unoQ_docker/node_red/data` | `/data` | `1000:1000` | Node-RED `settings.js`, flows, and runtime state |
| `dozzle` | `unoQ_docker/dozzle/data` | `/data` | `0:0` | Dozzle UI preferences |
| `gateway` | `unoQ_gateway/data` | `/var/lib/unoq_gateway` | `10001:10001` | Gateway embedded SQLite database (`gateway.db`) |

---

## 5. Manual Compose Commands (If Needed)

Run from `unoQ_docker/compose/` (always preserve `.env` and never run `docker compose down -v`):

- Validate resolved Compose configuration: `docker compose config`
- Check container status and health: `docker compose ps`
- Restart or update a single service: `docker compose up -d --no-deps --build gateway`
- Stop stack while retaining all persistent data: `docker compose down`
