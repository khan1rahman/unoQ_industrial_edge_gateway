# UNO Q Edge Gateway — Docker Deployment Foundation

Initial containerized infrastructure for the Arduino UNO Q Industrial IoT Edge Gateway (target: Debian 13 ARM64, checkout path: `/home/arduino/unoq_edge_gateway`).

> **Scope note:** This foundation includes the 5 initial core services. FastAPI backend and web frontend services will be added in a subsequent stage.

---

## 1. Services

| Service | Image | Purpose | Default Host Binding |
|---|---|---|---|
| `mosquitto` | `eclipse-mosquitto:2.0.22` | Local MQTT broker for field devices and internal gateway/Node-RED messaging. | `127.0.0.1:11883 -> 1883` |
| `influxdb` | `influxdb:2.7.12-alpine` | InfluxDB 2.x time-series database for normalized telemetry and historical metrics. | `127.0.0.1:18086 -> 8086` |
| `node_red` | `nodered/node-red:4.0.9` | Local flow automation, protocol prototyping, and diagnostic dashboarding. | `127.0.0.1:11880 -> 1880` |
| `dozzle` | `amir20/dozzle:v8.14.12` | Lightweight real-time container log viewer (read-only Docker socket access). | `127.0.0.1:18080 -> 8080` |
| `gateway` | `unoq-edge-gateway` (built locally) | Minimal Python gateway placeholder verifying SQLite persistence and internal service reachability. | None (internal network only) |

All services communicate over the internal Docker bridge network `unoq_edge_internal` using service DNS names (`mosquitto`, `influxdb`, `node_red`, `gateway`).

---

## 2. UNO Q Host Constraints & Port Safety

- **Existing native services:** Default host bindings use loopback (`127.0.0.1`) and non-conflicting offset ports (`11883`, `18086`, `11880`, `18080`) so this stack does not assume native services on `1883`, `8086`, `1880`, or `8080` have already been removed.
- **Arduino App Lab isolation:** Do not modify `/home/arduino/Arduino` or `/home/arduino/ArduinoApps`, and do not mount them into containers.
- **Limited root filesystem:** All services use bounded Docker `json-file` log rotation (`10m` × `3` files) and InfluxDB defaults to a `30d` retention window (`INFLUXDB_INIT_RETENTION`).

---

## 3. Configuration & Directory Preparation

1. Prepare the 7 persistent bind-mount directories from the repository root:
   ```bash
   python3 scripts/setup/prepare_docker_dirs.py
   ```
   On Linux hosts (such as UNO Q Debian 13 ARM64), ensure directory ownership matches the container UIDs/GIDs before starting services (see `scripts/setup/prepare_docker_dirs.py --apply-chown` with `sudo` or run the printed `chown` commands).
2. Copy the environment template beside `compose.yaml`:
   ```bash
   cd unoQ_docker/compose
   cp .env.example .env
   ```
3. Edit `.env` and replace every `change_me_*` placeholder (username, password, and InfluxDB admin token). Never commit `.env` to Git.
4. Review service configuration templates:
   - `unoQ_docker/mosquitto/config/mosquitto.conf` — mounted read-only into `mosquitto`. Before changing `MOSQUITTO_HOST_BIND` from `127.0.0.1` to `0.0.0.0` for LAN devices, disable `allow_anonymous` and configure `password_file`/`acl_file` outside Git.
   - `unoQ_gateway/config/gateway.json` — mounted read-only into `gateway` at `/app/config/gateway.json`.

---

## 4. Startup, Independent Updates, and Shutdown

Run commands from `unoQ_docker/compose/`:

- **Validate resolved Compose configuration:**
  ```bash
  docker compose config
  ```
- **Build and start all services:**
  ```bash
  docker compose up -d --build
  ```
- **Check container status and health:**
  ```bash
  docker compose ps
  ```
- **Restart or update a single service independently:**
  ```bash
  docker compose restart mosquitto
  docker compose up -d --no-deps --build gateway
  ```
- **Stop stack (preserves persistent bind-mounted directories):**
  ```bash
  docker compose down
  ```

---

## 5. Persistent Data Locations (Project Bind Mounts)

Configuration and application source remain tracked in Git (`unoQ_docker/mosquitto/config/mosquitto.conf`, `unoQ_gateway/config/`, `unoQ_gateway/app/`). Runtime state is persisted in repository-relative bind mounts whose runtime contents are excluded by `.gitignore` (while `.gitkeep` placeholders remain tracked):

| Service | Host Directory (relative to repo root) | Container Mount | Linux UID:GID | Stored Data |
|---|---|---|---|---|
| `mosquitto` | `unoQ_docker/mosquitto/data` | `/mosquitto/data` | `1883:1883` | MQTT persistence database (`mosquitto.db`) |
| `mosquitto` | `unoQ_docker/mosquitto/log` | `/mosquitto/log` | `1883:1883` | Broker log directory (stdout logging enabled by default) |
| `influxdb` | `unoQ_docker/influxdb/data` | `/var/lib/influxdb2` | `1000:1000` | InfluxDB 2.x time-series engine and buckets |
| `influxdb` | `unoQ_docker/influxdb/config` | `/etc/influxdb2` | `1000:1000` | InfluxDB runtime configuration (`influx-configs`) |
| `node_red` | `unoQ_docker/node_red/data` | `/data` | `1000:1000` | Node-RED flows, settings, and installed nodes |
| `dozzle` | `unoQ_docker/dozzle/data` | `/data` | `0:0` | Dozzle UI preferences |
| `gateway` | `unoQ_gateway/data` | `/var/lib/unoq_gateway` | `10001:10001` | Gateway embedded SQLite database (`gateway.db`) |

---

## 6. Pending UNO Q Target Validation

Before and during initial bring-up on the UNO Q hardware:
1. Verify available disk space (`df -h`) on the UNO Q root filesystem.
2. Run `sudo python3 scripts/setup/prepare_docker_dirs.py --apply-chown` so bind-mount directories have the verified container UID:GID ownership on Debian 13 ARM64.
3. Check active listening ports on the UNO Q (`ss -tulnp`) to confirm `11883`, `18086`, `11880`, and `18080` are free while native services remain installed.
4. Run `docker compose up -d --build` on UNO Q ARM64 and verify all 5 containers reach `healthy` in `docker compose ps`.
5. Confirm `/home/arduino/Arduino` and `/home/arduino/ArduinoApps` remain untouched and Arduino App Lab operates normally.
