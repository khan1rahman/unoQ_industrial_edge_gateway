\# UNO Q Industrial Edge Gateway

\# Project Directory Structure and Module Responsibilities



\*\*Document ID:\*\* UNOQ-EDGE-ARCH-002  

\*\*Version:\*\* 0.1  

\*\*Document Status:\*\* PROPOSED  

\*\*Project Status:\*\* IN PROGRESS  

\*\*Repository:\*\* unoQ\_industrial\_edge\_gateway  

\*\*Last Updated:\*\* 10 December 2026



\---



\# 1. Purpose



This document defines the repository directory structure and responsibilities of individual project modules.



The repository follows a modular monorepo architecture.



The objective is to maintain a clean separation between:



\- Gateway application.

\- Hardware interfaces.

\- Field-device firmware.

\- Docker infrastructure.

\- AWS integration.

\- Backend application.

\- Frontend application.

\- Architecture and engineering documentation.

\- Testing and deployment scripts.



The directory structure is designed to support independent development, testing, maintenance and deployment.



\# 2. Repository Root



&#x20;   unoQ\_industrial\_edge\_gateway/

&#x20;   │

&#x20;   ├── README.md

&#x20;   ├── LICENSE

&#x20;   ├── .gitignore

&#x20;   ├── .dockerignore

&#x20;   ├── .env.example

&#x20;   │

&#x20;   ├── architecture/

&#x20;   ├── unoQ\_gateway/

&#x20;   ├── unoQ\_hardware\_interface/

&#x20;   ├── esp32\_devices/

&#x20;   ├── esp12f\_devices/

&#x20;   ├── unoQ\_docker/

&#x20;   ├── unoQ\_server\_configs/

&#x20;   ├── aws\_integration/

&#x20;   ├── backend/

&#x20;   ├── frontend/

&#x20;   ├── docs/

&#x20;   ├── tests/

&#x20;   ├── scripts/

&#x20;   └── terminal/



The terminal directory is reserved for personal study records and is excluded from Git tracking.



\# 3. Directory Responsibilities



\## 3.1 architecture/



Contains system design and engineering decisions.



&#x20;   architecture/

&#x20;   ├── system\_architecture/

&#x20;   ├── network\_architecture/

&#x20;   ├── hardware\_architecture/

&#x20;   ├── software\_architecture/

&#x20;   ├── data\_flow/

&#x20;   ├── security\_architecture/

&#x20;   ├── decisions/

&#x20;   ├── diagrams/

&#x20;   ├── PROJECT\_ARCHITECTURE.md

&#x20;   └── PROJECT\_DIRECTORY\_STRUCTURE.md



Responsibilities:



\- System architecture.

\- Hardware architecture.

\- Network topology.

\- Software component relationships.

\- Protocol data flows.

\- Security design.

\- Architecture decision records.



\## 3.2 unoQ\_gateway/



Contains the main gateway application running on the UNO Q Linux MPU.



&#x20;   unoQ\_gateway/

&#x20;   ├── app/

&#x20;   │   ├── core/

&#x20;   │   ├── device\_manager/

&#x20;   │   ├── protocol\_manager/

&#x20;   │   ├── data\_normalizer/

&#x20;   │   ├── rules\_engine/

&#x20;   │   ├── command\_manager/

&#x20;   │   ├── cloud\_connector/

&#x20;   │   └── diagnostics/

&#x20;   ├── config/

&#x20;   ├── tests/

&#x20;   ├── requirements.txt

&#x20;   └── Dockerfile



Responsibilities:



\- Gateway application lifecycle.

\- Field-device registration.

\- Protocol adapter management.

\- Telemetry normalization.

\- Local processing and rules.

\- Command dispatch.

\- AWS IoT Core communication.

\- Diagnostics and application logging.



\## 3.3 unoQ\_hardware\_interface/



Contains hardware-interface implementations and Linux-to-MCU integration.



&#x20;   unoQ\_hardware\_interface/

&#x20;   ├── arduino\_bridge/

&#x20;   ├── gpio/

&#x20;   ├── adc/

&#x20;   ├── pwm/

&#x20;   ├── uart/

&#x20;   ├── i2c/

&#x20;   ├── spi/

&#x20;   └── can/



Responsibilities:



\- Arduino Bridge integration.

\- MCU peripheral access.

\- Hardware abstraction.

\- Sensor and actuator interfacing.

\- Communication between Linux applications and MCU firmware.



Hardware access must be validated against UNO Q electrical specifications and available interfaces.



\## 3.4 esp32\_devices/



Contains independent ESP32 field-device firmware projects.



&#x20;   esp32\_devices/

&#x20;   ├── environment\_monitor/

&#x20;   ├── energy\_monitor/

&#x20;   ├── modbus\_slave/

&#x20;   ├── can\_node/

&#x20;   └── common/



Responsibilities:



\- Environmental monitoring.

\- Energy monitoring using PZEM-004T.

\- Modbus RTU slave implementation.

\- CAN communication.

\- Shared firmware components.



Each field device should have its own firmware configuration and build instructions.



\## 3.5 esp12f\_devices/



Contains ESP8266 ESP-12F firmware projects.



&#x20;   esp12f\_devices/

&#x20;   └── four\_channel\_relay/



Responsibilities:



\- Four-channel relay control.

\- MQTT connectivity.

\- Remote command execution.

\- Relay state reporting.

\- Command acknowledgement.



\## 3.6 unoQ\_docker/



Contains Docker and Docker Compose deployment definitions.



&#x20;   unoQ\_docker/

&#x20;   ├── compose/

&#x20;   │   ├── compose.yaml

&#x20;   │   ├── compose.dev.yaml

&#x20;   │   └── compose.prod.yaml

&#x20;   ├── mosquitto/

&#x20;   │   ├── config/

&#x20;   │   └── data/

&#x20;   ├── influxdb/

&#x20;   │   └── config/

&#x20;   ├── sqlite/

&#x20;   │   └── data/

&#x20;   ├── node\_red/

&#x20;   │   └── data/

&#x20;   ├── dozzle/

&#x20;   │   └── config/

&#x20;   ├── gateway/

&#x20;   ├── backend/

&#x20;   ├── frontend/

&#x20;   └── monitoring/



Responsibilities:



\- Docker Compose configuration.

\- Container image definitions.

\- Service configuration.

\- Health checks.

\- Container networking.

\- Persistent volume definitions.

\- Deployment profiles.

\- Monitoring configuration.



SQLite is an embedded database. Its database files will be accessed by the owning application container and stored persistently.



Dozzle will provide container log visibility.



Actual persistent production data will reside on the UNO Q host in controlled Docker volumes. Runtime database data must not be committed to Git.



\## 3.7 unoQ\_server\_configs/



Contains documented host-level configuration and migration records.



&#x20;   unoQ\_server\_configs/

&#x20;   ├── users/

&#x20;   ├── ssh/

&#x20;   ├── networking/

&#x20;   ├── system/

&#x20;   └── migration/



Responsibilities:



\- Linux administration design.

\- SSH configuration documentation.

\- User and permission design.

\- Host networking documentation.

\- Service migration records.

\- Host configuration procedures.



Live passwords, private keys and credentials must not be stored here.



\## 3.8 aws\_integration/



Contains AWS infrastructure definitions, application integration and deployment documentation.



&#x20;   aws\_integration/

&#x20;   ├── iot\_core/

&#x20;   │   ├── policies/

&#x20;   │   └── topic\_design/

&#x20;   ├── rules\_engine/

&#x20;   ├── lambda/

&#x20;   │   ├── telemetry\_processor/

&#x20;   │   └── command\_processor/

&#x20;   ├── dynamodb/

&#x20;   ├── ec2/

&#x20;   ├── iam/

&#x20;   └── deployment/



Responsibilities:



\- AWS IoT Things and certificates.

\- AWS IoT policies.

\- MQTT topic design.

\- Rules Engine configuration.

\- Lambda functions.

\- DynamoDB schema and access.

\- EC2 deployment.

\- IAM roles and policies.

\- Cloud deployment procedures.



Private certificates, keys and credentials must never be committed.



\## 3.9 backend/



Contains the cloud application backend.



&#x20;   backend/

&#x20;   ├── app/

&#x20;   │   ├── api/

&#x20;   │   ├── services/

&#x20;   │   ├── database/

&#x20;   │   ├── models/

&#x20;   │   └── core/

&#x20;   ├── tests/

&#x20;   ├── requirements.txt

&#x20;   └── Dockerfile



Responsibilities:



\- FastAPI application.

\- Device-management APIs.

\- Telemetry retrieval.

\- Command management.

\- DynamoDB integration.

\- Application authentication and authorization.



\## 3.10 frontend/



Contains the monitoring and device-management interface.



&#x20;   frontend/

&#x20;   ├── src/

&#x20;   ├── public/

&#x20;   ├── tests/

&#x20;   ├── package.json

&#x20;   └── Dockerfile



Responsibilities:



\- Device dashboard.

\- Gateway health monitoring.

\- Sensor visualization.

\- Energy monitoring.

\- Remote relay control.

\- Historical telemetry.

\- Command status.



\## 3.11 docs/



Contains engineering documentation and verified evidence.



&#x20;   docs/

&#x20;   ├── development/

&#x20;   ├── installation/

&#x20;   ├── configuration/

&#x20;   ├── operation/

&#x20;   ├── security/

&#x20;   ├── troubleshooting/

&#x20;   ├── deployment/

&#x20;   ├── test\_reports/

&#x20;   └── terminal\_logs/



Responsibilities:



\- Installation procedures.

\- Configuration guides.

\- Operational instructions.

\- Security documentation.

\- Troubleshooting.

\- Deployment instructions.

\- Test reports.

\- Sanitized terminal evidence.



Personal terminal study records remain outside Git tracking in the root terminal directory.



\## 3.12 tests/



Contains system-wide testing.



&#x20;   tests/

&#x20;   ├── unit/

&#x20;   ├── integration/

&#x20;   ├── protocol/

&#x20;   ├── security/

&#x20;   └── system/



Responsibilities:



\- Unit testing.

\- Cross-module integration testing.

\- Protocol testing.

\- Security validation.

\- End-to-end system testing.



Module-specific tests may also reside inside their respective module directories.



\## 3.13 scripts/



Contains reusable automation and administration scripts.



&#x20;   scripts/

&#x20;   ├── setup/

&#x20;   ├── deployment/

&#x20;   ├── backup/

&#x20;   └── diagnostics/



Responsibilities:



\- Environment setup.

\- Deployment automation.

\- Backup and recovery.

\- Diagnostics.



Scripts must document their prerequisites and effects before execution.



\# 4. Modular Development Strategy



Each major module should maintain a clearly defined responsibility.



| Module | Primary development responsibility |

|---|---|

| unoQ\_gateway | Gateway application |

| unoQ\_hardware\_interface | MCU and peripheral integration |

| esp32\_devices | ESP32 firmware |

| esp12f\_devices | ESP12F firmware |

| unoQ\_docker | Infrastructure deployment |

| aws\_integration | AWS services and policies |

| backend | Backend APIs |

| frontend | Dashboard |



\# 5. AI-Assisted Development Ownership



The project will use multiple AI development tools.



| Tool | Primary responsibility |

|---|---|

| ChatGPT | Architecture, technical guidance, AWS policy guidance and review |

| Codex | Firmware and hardware-interface development |

| Antigravity | Frontend and backend development |

| Human project owner | Requirements, integration decisions, code review, testing and deployment |



All contributions must follow the project's architecture and interface contracts.



\# 6. Git Synchronization and Conflict Prevention



The repository uses a monorepo structure.



Branch strategy:



\- main: Stable releases.

\- develop: Integration.

\- Feature branches: Isolated development.



Guidelines:



1\. Avoid unnecessary edits outside the assigned module.

2\. Do not modify shared interfaces without documenting the change.

3\. Use pull requests for significant integration.

4\. Validate module compatibility before merging.

5\. Keep generated files and build outputs out of source control.

6\. Keep credentials and runtime data out of Git.

7\. Update documentation when architecture or interfaces change.



\# 7. Interface Contract Management



The following interfaces require explicit version-controlled specifications:



\- MQTT topic hierarchy and payload schema.

\- Modbus register maps.

\- CAN identifiers and payload definitions.

\- UART message formats.

\- Gateway internal APIs.

\- Backend REST APIs.

\- AWS IoT topics.

\- DynamoDB data model.



This prevents independently developed modules from becoming incompatible.



\# 8. Configuration and Data Separation



Configuration and runtime data must be separated.



Configuration:



\- Version-controlled templates.

\- Documented settings.

\- Non-sensitive defaults.



Secrets:



\- External secret files or secure secret-management mechanisms.

\- Never committed to Git.



Runtime data:



\- Docker volumes.

\- Database files.

\- Application state.

\- Persistent logs where required.



\# 9. Directory Structure Change Management



Any significant change to the repository layout must be documented.



The architecture directory is the authoritative location for structural decisions.



Directory names should follow the agreed project naming convention, using underscores for multiword names where appropriate.



\# 10. Final Objective



The repository should remain understandable and maintainable as the system grows.



An engineer should be able to identify each module, understand its responsibility, locate its configuration, execute its tests and deploy it without needing to understand unrelated modules.



\*\*Design principle: Clear ownership. Modular implementation. Controlled integration. Independent deployment. Reproducible engineering.\*\*

