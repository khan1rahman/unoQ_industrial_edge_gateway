# UNO Q Industrial Edge Gateway — Complete End-to-End Setup & Installation Guide

This directory is the single reference for deploying the **UNO Q Industrial Edge Gateway** from a brand-new Arduino UNO Q, flashing STM32 and ESP32 field devices, connecting industrial PLCs/VFDs over Modbus RTU, and bridging telemetry/commands with **AWS IoT Core** and **Amazon S3**.

> **Security & Credentials Notice**
> - This guide contains **no** real passwords, tokens, Wi-Fi keys, AWS account IDs, or certificates.
> - Several host-level steps require your **UNO Q Linux `sudo` password**. Enter your own user `sudo` password when prompted by the terminal or when configuring the Web UI updater.
> - Never commit `.env`, `secrets/`, `aws_secrets/`, `include/credentials.h`, or `.pem`/`.key`/`.crt` files to Git.

---

## Directory Index (`setup_guide/`)

| File | Purpose |
| --- | --- |
| `README.md` | Master step-by-step installation, wiring, onboarding, PLC/VFD, and AWS setup guide |
| `unoq_deployment.md` | UNO Q Stage 1 LAN + TLS + Dynamic Security + Docker Compose reference |
| `esp32_unoq_communication_requirements.txt` | ESP32 Sensor (`sensor_v1`) onboarding, MQTT TLS, LWT, and telemetry spec |
| `esp32_4ch_relay_unoq_communication_requirements.txt` | ESP32 4-Channel Relay (`4ch_relay_module`) onboarding, per-relay commands, and status spec |
| `esp32_unoq_modbus_requirements.txt` | ESP32 Modbus RTU slave register map and UART/RS485 spec |
| `aws01.txt` | AWS IoT Core Thing, Certificate, Policy, and mTLS bidirectional test guide |
| `aws02.txt` | AWS IoT Rule -> SQS Standard Queue + DLQ -> Lambda (300s GZIP) -> S3 batching guide |

---

## Placeholders & Editables Reference

Replace every `<PLACEHOLDER>` below with your own environment values wherever it appears in commands, firmware headers, or AWS policies:

| Placeholder | Replace With | Where Used |
| --- | --- | --- |
| `<UNOQ_LAN_IP>` | Static/reserved LAN IP of your UNO Q (e.g. `192.168.68.129`) | `deploy_unoq.sh`, ESP32 `credentials.h`, Browser UI |
| `<UNOQ_USER>` | UNO Q Linux username (default: `arduino`) | SSH, `systemd` services |
| `<UNOQ_SUDO_PASSWORD>` | Your UNO Q Linux `sudo` password (enter manually when prompted; never commit) | `deploy_unoq.sh`, `install_*.sh`, Web UI System card |
| `<REPO_URL>` | `https://github.com/khan1rahman/unoQ_industrial_edge_gateway.git` (or your fork) | `git clone`, Web UI System card |
| `<GITHUB_USERNAME>` | Your GitHub username | `git pull`, Web UI System card |
| `<GITHUB_PAT>` | GitHub Personal Access Token (with repo read access) | `git pull`, Web UI System card |
| `<WIFI_SSID>` | 2.4 GHz Wi-Fi network name for ESP32 devices | ESP32 `include/credentials.h` |
| `<WIFI_PASSWORD>` | Wi-Fi password for ESP32 devices | ESP32 `include/credentials.h` |
| `<MQTT_ONBOARDING_PASSWORD>` | Generated in `secrets/esp32_onboarding.env` or `secrets/esp32_relay_onboarding.env` on UNO Q | ESP32 `include/credentials.h` |
| `<FACTORY_ONBOARDING_TOKEN>` | Generated in `secrets/esp32_onboarding.env` or `secrets/esp32_relay_onboarding.env` on UNO Q | ESP32 `include/credentials.h` |
| `<UNOQ_CA_CERT_PEM>` | Contents of `/home/arduino/unoq_edge_gateway/unoQ_docker/mosquitto/unoq_mosquitto_certs/ca.crt` | ESP32 `include/certs.h` |
| `<AWS_ACCOUNT_ID>` | Your 12-digit AWS account ID | AWS IoT Policy & IAM policies (`aws01.txt`, `aws02.txt`) |
| `<AWS_REGION>` | Your AWS region (e.g. `ap-south-1`, `us-east-1`) | AWS IoT Policy & ARNs |
| `<AWS_IOT_ENDPOINT>` | Your AWS IoT Core ATS endpoint (`<id>-ats.iot.<AWS_REGION>.amazonaws.com`) | Web UI **System & Cloud** card |
| `<AWS_IOT_CLIENT_ID>` | Gateway MQTT client ID (default: `unoq_gateway_01`) | AWS IoT Policy & Web UI **System & Cloud** |
| `<AWS_IOT_TOPIC_PREFIX>` | Gateway topic prefix (default: `unoq/unoq_gateway_01`) | AWS IoT Policy, IoT Rule, Web UI **System & Cloud** |
| `<S3_BUCKET_NAME>` | Globally unique S3 bucket name for telemetry archives (e.g. `unoq-edge-gateway-telemetry`) | `aws02.txt` |

---

## Step 1 — UNO Q OS Prerequisites & Repository Clone

Run these on a fresh **Arduino UNO Q** (Debian/Linux aarch64):

1. Verify prerequisites are installed:
   - `docker` and `docker compose` (v2 plugin)
   - `git`, `python3`, `openssl`, `curl`
   - `arduino-cli` with core `arduino:zephyr` installed (required for flashing STM32)
2. Clone the gateway branch (`develop`):
   ```bash
   git clone -b develop <REPO_URL> /home/arduino/unoq_edge_gateway
   cd /home/arduino/unoq_edge_gateway
   ```
3. Confirm your UNO Q LAN IP (`ip -4 addr show`). If your UNO Q LAN IP is not `192.168.68.129`, set `UNOQ_LAN_IP=<UNOQ_LAN_IP>` before running the deployment script in Step 2.

---

## Step 2 — Deploy the UNO Q Docker Edge Stack

1. Run the automated deployment script (you will be prompted for your `<UNOQ_SUDO_PASSWORD>`):
   ```bash
   cd /home/arduino/unoq_edge_gateway
   UNOQ_LAN_IP=<UNOQ_LAN_IP> bash scripts/deployment/deploy_unoq.sh
   ```
2. What `deploy_unoq.sh` creates and starts automatically:
   - Generates `unoQ_docker/compose/.env` (strong random InfluxDB/service credentials, `chmod 600`).
   - Generates `secrets/esp32_onboarding.env` and `secrets/esp32_relay_onboarding.env`.
   - Generates Mosquitto CA + server TLS certificates in `unoQ_docker/mosquitto/unoq_mosquitto_certs/`.
   - Initializes Mosquitto Dynamic Security (`allow_anonymous false`, port `8883` TLS).
   - Builds and starts all 8 containers: `unoq_mosquitto`, `unoq_influxdb`, `unoq_node_red`, `unoq_dozzle`, `unoq_gateway`, `unoq_backend`, `unoq_webui`, `unoq_aws_bridge`.
   - Creates InfluxDB buckets (`telemetry_sensor`, `telemetry_relay`, `telemetry_modbus`, `telemetry_raw`) and deploys Node-RED flows.
3. Verify the Web UI is reachable from your browser:
   - `http://<UNOQ_LAN_IP>:3000/`

---

## Step 3 — Install Host `systemd` Services

Run each of these once on UNO Q (enter `<UNOQ_SUDO_PASSWORD>` when prompted) so all host bridges and boot auto-start work across power cycles:

```bash
cd /home/arduino/unoq_edge_gateway
bash scripts/deployment/install_compose_boot_service.sh
bash scripts/deployment/install_updater_service.sh
bash unoQ_oled_bridge/systemd/install_oled_service.sh
bash unoQ_stm32_firmware/systemd/install_modbus_service.sh
```

Verify all 4 services are `active (running)`:
```bash
sudo systemctl status unoq-compose-boot.service unoq-updater.service unoq-oled-bridge.service unoq-modbus-poller.service --no-pager
```

---

## Step 4 — UNO Q Hardware Wiring & STM32 Firmware (OLED + Modbus)

### 4.1 I2C OLED Display (SH1106 1.3") Wiring
| OLED Pin | UNO Q Header Pin | Notes |
| --- | --- | --- |
| `VCC` | `3.3V` | **Use 3.3V** (not 5V) |
| `GND` | `GND` | Common ground |
| `SDA` | `SDA (Pin 20)` | I2C data |
| `SCL` | `SCL (Pin 21)` | I2C clock |

### 4.2 Modbus RTU Wiring (UNO Q STM32 `Serial1`)
- **Option A — Direct 3.3V UART TTL** (for ESP32 Modbus slave testing, `MODBUS_USE_RS485 = 0`):
  | External Device | UNO Q Pin | Notes |
  | --- | --- | --- |
  | `TX` (e.g. ESP32 `GPIO 17`) | `D0 (RX)` | 3.3V logic only |
  | `RX` (e.g. ESP32 `GPIO 16`) | `D1 (TX)` | 3.3V logic only |
  | `GND` | `GND` | Common ground required |
- **Option B — Industrial RS485 Transceiver (MAX485 / SP3485)** (for PLCs & VFDs):
  - Connect UNO Q `D0 (RX)` -> `RO`, `D1 (TX)` -> `DI`, and the configured DE/RE GPIO in `unoQ_stm32_firmware/unoq_stm32_node/config.h` -> `DE+RE`, powered at `3.3V`, with `A`/`B` wired to the PLC/VFD RS485 bus.

### 4.3 Flash STM32U585 Firmware (only needed if STM32 is blank or updated)
```bash
arduino-cli compile --fqbn arduino:zephyr:unoq -u \
  /home/arduino/unoq_edge_gateway/unoQ_stm32_firmware/unoq_stm32_node
```
Once flashed, `unoq-oled-bridge.service` displays `GW : ONLINE`, Wi-Fi IP, device statuses, and onboarding alerts on the OLED.

---

## Step 5 — ESP32 Field Devices (Separate `esp32-firmware` Branch)

ESP32 PlatformIO projects live on the dedicated `esp32-firmware` branch so UNO Q stays gateway-only.

### 5.1 Clone ESP32 Firmware on Your Development PC
```bash
git clone -b esp32-firmware --single-branch <REPO_URL> esp32_firmware_workspace
```
Inside `esp32_devices/esp32_mqtt_device/`:
- `device01` — Environmental Sensor (`sensor` / `sensor_v1`, DHT11 + Ultrasonic)
- `device02` — 4-Channel Smart Relay (`relay_module` / `4ch_relay_module`)
- `device03` — Modbus RTU Slave (`modbus_rtu` / `modbus_slave_v1`, 9600 8N1)

### 5.2 Retrieve Provisioning Files from UNO Q
Open `http://<UNOQ_LAN_IP>:3000/system/` -> **ESP32 Provisioning & Firmware Paths** card:
1. Click **Download `ca.crt`** (or copy `/home/arduino/unoq_edge_gateway/unoQ_docker/mosquitto/unoq_mosquitto_certs/ca.crt` from UNO Q).
2. Read the onboarding credentials on UNO Q (requires terminal access on UNO Q):
   - Sensor (`device01`): `cat /home/arduino/unoq_edge_gateway/secrets/esp32_onboarding.env`
   - 4-CH Relay (`device02`): `cat /home/arduino/unoq_edge_gateway/secrets/esp32_relay_onboarding.env`

### 5.3 Configure & Flash `device01` / `device02`
1. Copy `include/credentials.h.example` to `include/credentials.h`.
2. Edit `include/credentials.h`:
   - Set `WIFI_SSID` = `<WIFI_SSID>` and `WIFI_PASSWORD` = `<WIFI_PASSWORD>`.
   - Set `MQTT_BROKER_HOST` = `<UNOQ_LAN_IP>`.
   - Set `MQTT_ONBOARDING_PASSWORD` = `<MQTT_ONBOARDING_PASSWORD>` and `FACTORY_ONBOARDING_TOKEN` = `<FACTORY_ONBOARDING_TOKEN>`.
3. Edit `include/certs.h` and paste `<UNOQ_CA_CERT_PEM>` into `MQTT_ROOT_CA`.
4. Flash with PlatformIO (`pio run -t upload`).

### 5.4 Approve Onboarding in the Web UI
1. When the ESP32 boots, it connects over TLS (`8883`) as `esp32_device_sensor` or `esp32_device_relay` and publishes an onboarding request to `unoq_gateway/request/onboarding/`.
2. A **Pending Device Onboarding** popup appears in the Web UI (`http://<UNOQ_LAN_IP>:3000/`).
3. Click **Approve**. The gateway provisions per-device Mosquitto Dynamic Security credentials, returns them on `unoq_gateway/status/onboarding`, and the ESP32 saves them to NVS and begins publishing telemetry.

---

## Step 6 — Connecting Industrial PLCs & VFDs (Modbus RTU)

1. Wire the PLC or VFD RS485 terminals (`A+`, `B-`, `GND`) to the UNO Q RS485 transceiver (Step 4.2 Option B), configured for `9600 8N1` (matching `unoQ_stm32_firmware/unoq_stm32_node/config.h`).
2. Note the PLC/VFD **Slave ID** (e.g., `1`) and register addresses from the vendor manual (Holding `FC03/06`, Input `FC04`, Coils `FC01/05`).
3. Open `http://<UNOQ_LAN_IP>:3000/modbus/`:
   - **Read any register range (0–65535):** Choose `Holding (FC03/06)`, `Input (FC04)`, or `Coil (FC01/05)`, enter start `Addr` and `Count` (up to 16), and click **Read** to inspect Decimal + Hex values.
   - **Write any register or coil:** Enter `Addr` and `Value`, and click **Write** (e.g. VFD frequency setpoint or PLC control word).
   - **Bookmark registers:** Enter a label (e.g. `VFD Frequency Hz`) and click **Save Addr** to persist it in SQLite (`modbus_registers`) for quick one-click reads.

---

## Step 7 — AWS IoT Core & Amazon S3 Setup

Full step-by-step AWS instructions are in `setup_guide/aws01.txt` and `setup_guide/aws02.txt`. Summary:

### 7.1 AWS IoT Core (`aws01.txt`)
1. In AWS IoT Core, create a Thing (e.g. `unoQ_edge_gateway`) and auto-generate a certificate + keys (`AmazonRootCA1.pem`, `device_certificate.pem.crt`, `private.pem.key`).
2. Create IoT Policy `unoq_edge_gateway_policy` with `<AWS_REGION>` and `<AWS_ACCOUNT_ID>` allowing:
   - `iot:Connect`: `arn:aws:iot:<AWS_REGION>:<AWS_ACCOUNT_ID>:client/<AWS_IOT_CLIENT_ID>`
   - `iot:Publish`:
     - `arn:aws:iot:<AWS_REGION>:<AWS_ACCOUNT_ID>:topic/<AWS_IOT_TOPIC_PREFIX>/telemetry/*`
     - `arn:aws:iot:<AWS_REGION>:<AWS_ACCOUNT_ID>:topic/<AWS_IOT_TOPIC_PREFIX>/alerts/*`
     - `arn:aws:iot:<AWS_REGION>:<AWS_ACCOUNT_ID>:topic/<AWS_IOT_TOPIC_PREFIX>/status/devices`
   - `iot:Subscribe`: `arn:aws:iot:<AWS_REGION>:<AWS_ACCOUNT_ID>:topicfilter/<AWS_IOT_TOPIC_PREFIX>/cmd/+`
   - `iot:Receive`: `arn:aws:iot:<AWS_REGION>:<AWS_ACCOUNT_ID>:topic/<AWS_IOT_TOPIC_PREFIX>/cmd/*`
3. Attach the policy to the certificate, activate the certificate, and attach the certificate to the Thing.

### 7.2 Upload Certificates & Connect from the Web UI
1. Open `http://<UNOQ_LAN_IP>:3000/system/` -> **EC2 & AWS IoT Core Sync**.
2. Select your real downloaded `AmazonRootCA1.pem`, `device_certificate.pem.crt`, and `private.pem.key` files and click **Upload Certificates & Keys** (stored in `aws_secrets/` with mode `0600`).
3. Enter `<AWS_IOT_ENDPOINT>`, port `8883`, client ID (`unoq_gateway_01`), topic prefix (`unoq/unoq_gateway_01`), check **Enable AWS IoT Core Bridge**, and click **Save Cloud & AWS Config**.
4. Within 5 seconds, the status pill changes to **AWS CONNECTED**.
5. Verify in AWS IoT **MQTT test client** by subscribing to `#` (uplink telemetry appears) and publishing `{"relay1": "on"}` to `<AWS_IOT_TOPIC_PREFIX>/cmd/<device_id>` (downlink control).

### 7.3 Batch Telemetry into Amazon S3 (`aws02.txt`)
Follow `setup_guide/aws02.txt` to route `<AWS_IOT_TOPIC_PREFIX>/telemetry/+` through **AWS IoT Rule -> SQS Standard Queue (+ DLQ) -> Lambda (300s batching, Python 3.12) -> Amazon S3 (`.jsonl.gz`)**.

---

## Step 8 — Updating UNO Q from the Web UI

1. Open `http://<UNOQ_LAN_IP>:3000/system/` -> **GitHub Repository & Credentials**.
2. Enter:
   - Repository URL: `<REPO_URL>`
   - Branch: `develop`
   - Git Username: `<GITHUB_USERNAME>`
   - GitHub Personal Access Token: `<GITHUB_PAT>`
   - UNO Q Sudo User Password: `<UNOQ_SUDO_PASSWORD>`
3. Click **Save Credentials**.
4. Anytime you push updates to GitHub, click **Fetch & Update from GitHub** in the UI; `unoq-updater.service` pulls `origin/develop` and reconciles changed containers automatically.
