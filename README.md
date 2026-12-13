# UNO Q Industrial Edge Gateway

**A modular, containerized Industrial IoT Edge Gateway built on Arduino UNO Q (Linux ARM64 + STM32U585), ESP32 field devices, Modbus RTU / I2C / MQTT TLS, FastAPI + Next.js, InfluxDB + SQLite, and AWS IoT Core + SQS + Lambda + S3.**

- **Project status:** DEPLOYED & END-TO-END VERIFIED  
- **Repository:** `unoQ_industrial_edge_gateway`  
- **Branches:**
  - `develop` — UNO Q Edge Gateway stack, STM32 firmware, FastAPI backend, Next.js Web UI, deployment scripts, and `setup_guide/`
  - `esp32-firmware` — Standalone PlatformIO firmware for ESP32 Sensor (`device01`), 4-Channel Smart Relay (`device02`), and Modbus RTU Slave (`device03`)
  - `project-report` — Comprehensive, password-protected technical project report PDF (`project_report/UNOQ_Edge_Gateway_Project_Report.pdf`)

---

## 1. Quick Start & Complete Setup Guide

Follow [`setup_guide/README.md`](setup_guide/README.md) for the complete, placeholder-based installation guide covering:
1. Deploying the 8-container Docker stack on Arduino UNO Q (`scripts/deployment/deploy_unoq.sh`)
2. Installing the 4 host `systemd` services (boot auto-start, UI-triggered GitHub updater, OLED bridge, Modbus poller)
3. Wiring & flashing the STM32U585 (SH1106 I2C OLED + Modbus RTU Master)
4. Cloning `esp32-firmware` and provisioning/onboarding ESP32 field nodes over MQTTS (`8883`)
5. Connecting industrial PLCs & VFDs over Modbus RTU (`0–65535` register read/write & bookmarks)
6. Connecting to AWS IoT Core (mTLS 1.2) and batching telemetry into Amazon S3 via IoT Rules, SQS, and Lambda

---

## 2. Implemented System Architecture

### Field Device Layer (`esp32-firmware` branch & Industrial Bus)
- **ESP32 Sensor Node (`device01`):** DHT11 temperature/humidity + ultrasonic distance over MQTTS (`8883`) with factory-token onboarding, NVS credential persistence, heartbeat, and unified LWT.
- **ESP32 4-Channel Smart Relay (`device02`):** Individual per-relay JSON downlink control (`{"relay1": "on"}`), status uplink, heartbeat, and unified LWT.
- **ESP32 Modbus RTU Slave (`device03`) & Industrial PLCs/VFDs:** RS485 / 3.3V UART TTL (`9600 8N1`), exposing Holding Registers (`FC03/06`), Input Registers (`FC04`), and Coils (`FC01/05`).

### Edge Gateway Layer (Arduino UNO Q)
- **STM32U585 Co-Processor (`unoQ_stm32_firmware`):** Zephyr-based modular firmware driving the 1.3" SH1106 I2C OLED display (`unoQ_oled_bridge`) and Modbus RTU Master over `Serial1` (`D0`/`D1`).
- **Host `systemd` Bridges:**
  - `unoq-compose-boot.service` — Waits for LAN IP and starts Docker Compose after power cycles.
  - `unoq-updater.service` — Executes UI-triggered `git pull` + `deploy_unoq.sh` reconciliation.
  - `unoq-oled-bridge.service` — Pushes live gateway health, Wi-Fi IP, device statuses, and onboarding alerts to the OLED.
  - `unoq-modbus-poller.service` — Polls Modbus slaves, publishes validated telemetry, and forwards register/coil writes.

### Local Docker Infrastructure (`unoQ_docker/compose/compose.yaml` — 8 Services)
| Container | Technology | Responsibility |
| --- | --- | --- |
| `unoq_mosquitto` | Eclipse Mosquitto 2.0.22 + Dynamic Security | TLS 1.2+ broker (`8883`), `allow_anonymous false`, per-device dynamic ACLs |
| `unoq_gateway` | Python Gatekeeper + HTTP Control | Factory-token onboarding, schema validation, LWT & fault tracking, Modbus command queue |
| `unoq_node_red` | Node-RED 4.0.9 | Routes validated telemetry into InfluxDB buckets and writes LWT/fault events to SQLite |
| `unoq_influxdb` | InfluxDB 2.7.12 | Time-series buckets (`telemetry_sensor`, `telemetry_relay`, `telemetry_modbus`, `telemetry_raw`) |
| `unoq_backend` | FastAPI + Uvicorn | 8 modular REST/WebSocket routers, SQLite (13 tables), `AutomationEngine`, AWS cert upload |
| `unoq_webui` | Next.js (Static Export) + Nginx | Multi-page dark-grey & mint glassmorphism UI on port `3000` |
| `unoq_aws_bridge` | Python + paho-mqtt (mTLS 1.2) | Bidirectional AWS IoT Core bridge with SQLite `aws_outbox` and 5s config hot-reload |
| `unoq_dozzle` | Dozzle v8.14.12 | Live container log monitoring on port `8080` |

### Cloud Layer (AWS)
- **AWS IoT Core:** Mutual TLS 1.2 (`8883`) with X.509 device certificate and least-privilege `unoq_edge_gateway_policy`.
- **Telemetry Archival Pipeline:** AWS IoT Rule (`unoq_telemetry_processing_rule`) → Amazon SQS Standard Queue (`unoq_telemetry_queue` + `unoq_factory_dlq`) → AWS Lambda (`unoq_telemetry_batch_processor`, 300s batching) → Amazon S3 (`*.jsonl.gz` Hive-partitioned objects).

---

## 3. Communication Protocols & Security

| Protocol | Port / Bus | Implementation Status |
| --- | --- | --- |
| MQTT over TLS 1.2+ | `8883` (LAN) / `8883` (AWS mTLS) | Deployed & verified (`allow_anonymous false`, Dynamic Security ACLs) |
| Modbus RTU | `Serial1` (`9600 8N1`, TTL / RS485) | Deployed & verified (FC01/03/04/05/06, 0–65535 UI Read/Write) |
| I2C | `SDA (20)` / `SCL (21)` | Deployed & verified (SH1106 1.3" OLED status display) |
| HTTP / REST & WebSockets | `8000` (FastAPI), `3000` (Web UI) | Deployed & verified |

- Private keys, `.env` files, `secrets/`, `aws_secrets/`, and `include/credentials.h` are excluded via `.gitignore`.
- AWS certificates and GitHub/sudo updater credentials can be managed directly from the Web UI (`/system/`).

---

## 4. Implementation Status

| Stage | Area | Status |
| --- | --- | --- |
| 1 | UNO Q Docker Compose + TLS Mosquitto + Dynamic Security + Gatekeeper | **Completed & Verified** |
| 2 | ESP32 Sensor & 4-Channel Relay MQTT Onboarding & Control | **Completed & Verified** |
| 3 | I2C SH1106 OLED Display & STM32 Router Bridge | **Completed & Verified** |
| 4 | Modbus RTU Master/Slave + Industrial PLC/VFD Register UI | **Completed & Verified** |
| 5 | SQLite (13 Tables) + InfluxDB Device-Type Buckets + Node-RED | **Completed & Verified** |
| 6 | FastAPI Modular Backend + Next.js Multi-Page Glassmorphism UI + Automation | **Completed & Verified** |
| 7 | AWS IoT Core Bidirectional mTLS Bridge + UI Certificate Upload | **Completed & Verified** |
| 8 | AWS IoT Rule → SQS (+ DLQ) → Lambda (300s GZIP) → S3 Archival | **Completed & Verified** |
| 9 | Setup Guide (`setup_guide/`), `esp32-firmware` & `project-report` Branches | **Completed & Published** |
| Future | CAN Bus Integration & EC2 Cloud UI Mirror | Optional Extension |

---

## 5. Key Directories

- [`setup_guide/`](setup_guide/README.md) — Complete installation, wiring, PLC/VFD, ESP32, and AWS guides
- `unoQ_gateway/` — MQTT gatekeeper, schema validator, and SQLite repository
- `unoQ_backend/` — FastAPI REST/WebSocket API and `AutomationEngine`
- `unoQ_webui/` — Next.js multi-page operator interface
- `unoQ_aws_bridge/` — AWS IoT Core mTLS bridge with SQLite outbox
- `unoQ_stm32_firmware/` & `unoQ_oled_bridge/` — STM32U585 firmware and Linux `systemd` bridges
- `unoQ_docker/` — Docker Compose stack, Mosquitto config, and Node-RED flows
- `scripts/deployment/` — Automated UNO Q deployment, boot auto-start, and UI-triggered updater
