\# UNO Q Industrial Edge Gateway

\# System Architecture and Engineering Design



\*\*Document ID:\*\* UNOQ-EDGE-ARCH-001  

\*\*Version:\*\* 0.1  

\*\*Document Status:\*\* PROPOSED  

\*\*Project Status:\*\* IN PROGRESS  

\*\*Last Updated:\*\* 10 December 2026



\---



\# 1. Architecture Overview



\## 1.1 Purpose



This document defines the proposed system architecture for the UNO Q Industrial Edge Gateway project.



The system will use Arduino UNO Q as the central edge computing platform, connecting distributed field devices with local infrastructure and AWS cloud services.



The gateway will support multiple communication protocols, local processing, persistent storage, offline operation and secure cloud communication.



\## 1.2 Architectural Objectives



1\. Multi-protocol field-device integration.

2\. Modular gateway software architecture.

3\. Independent deployment of software services.

4\. Containerized infrastructure using Docker and Docker Compose.

5\. Local data processing and storage.

6\. Secure cloud connectivity using mutual TLS.

7\. Cloud-side event processing and data management.

8\. Reliable operation during internet outages.

9\. Reproducible deployment and testing.

10\. Maintainable source code and documented interfaces.



\## 1.3 Implementation Status



All components in this document represent the proposed architecture unless explicitly marked otherwise.



Status definitions:



\- PLANNED: Designed but not implemented.

\- IN\_PROGRESS: Currently under development.

\- IMPLEMENTED: Development completed.

\- VERIFIED: Successfully tested with documented evidence.



\---



\# 2. Overall System Architecture



The system is divided into four major layers.



1\. Field Device Layer.

2\. Edge Gateway Layer.

3\. Local Infrastructure Layer.

4\. Cloud Infrastructure Layer.



\## 2.1 Field Device Layer



Distributed devices acquire sensor data, communicate with the gateway and execute commands.



Proposed devices:



| Device ID | Device | Purpose |

|---|---|---|

| FD-01 | ESP32 Environmental Node | Temperature, humidity, light and pressure |

| FD-02 | ESP32 Energy Node | Energy monitoring using PZEM-004T |

| FD-03 | ESP32 Modbus Node | Industrial register communication |

| FD-04 | ESP32 CAN Node | CAN frame communication |

| FD-05 | ESP12F Relay Node | Four-channel remote relay control |

| FD-06 | Arduino Nano | Additional serial or Modbus demonstration |



Additional sensors and peripherals:



\- LDR

\- Push buttons

\- OLED displays

\- Voltage sensors

\- Current sensors

\- Pressure sensors

\- Potentiometers

\- DHT11

\- WLED strips



\## 2.2 Edge Gateway Layer



Arduino UNO Q acts as the central gateway.



It contains two computing domains.



\### Qualcomm MPU



Responsibilities:



\- Debian Linux operating system.

\- Python gateway application.

\- Docker Engine and Docker Compose.

\- Local MQTT communication.

\- Protocol processing.

\- Data normalization.

\- Local databases.

\- Cloud connectivity.

\- Application APIs.

\- Diagnostics and monitoring.



\### STM32U585 MCU



Responsibilities:



\- Hardware-level interfacing.

\- GPIO.

\- ADC.

\- PWM.

\- UART.

\- I2C.

\- SPI.

\- Real-time hardware operations where supported.

\- Communication with the Linux MPU through Arduino Bridge.



The exact allocation of peripheral interfaces will be validated against UNO Q hardware documentation and pin availability.



\## 2.3 Local Infrastructure Layer



All new infrastructure services will be deployed using Docker containers managed through Docker Compose.



Proposed services:



| Service | Responsibility |

|---|---|

| Mosquitto | Local MQTT broker |

| Gateway | Protocol handling and edge processing |

| InfluxDB | Time-series data storage |

| SQLite | Persistent application databases |

| Node-RED | Local automation and visualization |

| Dozzle | Container log monitoring |

| FastAPI | Application backend |

| Frontend | Web dashboard |



SQLite is an embedded database library. Database files will be stored in persistent volumes and accessed by their owning application containers. We will not introduce an unnecessary standalone SQLite database server.



\## 2.4 Cloud Infrastructure Layer



AWS will provide secure remote connectivity, event processing, data storage and application hosting.



Proposed AWS services:



| Service | Responsibility |

|---|---|

| AWS IoT Core | Secure MQTT communication |

| IoT Rules Engine | Event routing |

| AWS Lambda | Event processing and business logic |

| DynamoDB | Cloud data persistence |

| EC2 | Application and backend hosting |

| IAM | Service permissions and access control |



\---



\# 3. Communication Architecture



\## 3.1 MQTT



Purpose:



\- ESP32 telemetry.

\- ESP12F relay commands.

\- Gateway-to-cloud communication.

\- Device status reporting.

\- Command acknowledgement.



Local MQTT broker: Mosquitto.



Cloud MQTT broker: AWS IoT Core.



\## 3.2 Modbus RTU



Field device: ESP32 acting as Modbus slave.



Gateway: UNO Q acting as Modbus master.



Physical interface: RS485 transceiver.



Responsibilities:



\- Register polling.

\- Register decoding.

\- Communication timeout handling.

\- Error detection.

\- Telemetry normalization.



\## 3.3 CAN Bus



Field device: ESP32 CAN node.



Gateway: Compatible CAN interface connected to UNO Q.



Responsibilities:



\- CAN frame reception.

\- CAN frame transmission.

\- Identifier-based processing.

\- Payload decoding.

\- Normalized telemetry generation.



The selected CAN controller and physical transceiver must be compatible with the chosen gateway interface.



\## 3.4 UART



Purpose:



\- Serial field-device communication.

\- External controller integration.

\- Diagnostic communication.



\## 3.5 I2C and SPI



Purpose:



\- Sensor acquisition.

\- Display integration.

\- Peripheral communication.



Interface allocation between the MPU and MCU will be verified before hardware connection.



\## 3.6 HTTP/REST



Purpose:



\- Gateway management.

\- Application APIs.

\- Cloud backend integration.

\- Device management.



\---



\# 4. Gateway Software Architecture



The gateway application will use a modular Python architecture.



Proposed modules:



| Module | Responsibility |

|---|---|

| Core | Application initialization and lifecycle |

| Device Manager | Device registration and identity |

| Protocol Manager | Protocol adapter management |

| Data Normalizer | Unified telemetry format |

| Rules Engine | Local processing and automation |

| Command Manager | Command dispatch and acknowledgement |

| Cloud Connector | AWS IoT Core communication |

| Diagnostics | Health checks and application logging |



Each module will expose defined interfaces.



Protocol-specific implementations should not unnecessarily depend on one another.



The gateway application will communicate with the local MQTT broker and the cloud connector through clearly defined interfaces.



\---



\# 5. Docker Architecture



\## 5.1 Containerization Strategy



Docker Engine and Docker Compose will manage the new infrastructure.



Each independently deployable service will have:



\- Dedicated Docker image.

\- Service-specific configuration.

\- Defined environment variables.

\- Persistent storage where required.

\- Health checks.

\- Controlled network access.

\- Independent upgrade procedure.



\## 5.2 Service Isolation



The following components will be independently deployable:



\- Mosquitto.

\- Gateway application.

\- InfluxDB.

\- Node-RED.

\- Dozzle.

\- Backend.

\- Frontend.



SQLite will use persistent database files managed by the owning application.



\## 5.3 Persistent Data



Persistent data will be stored separately from disposable container layers.



Planned persistent data:



\- MQTT broker configuration and data.

\- InfluxDB database.

\- SQLite database files.

\- Node-RED flows and configuration.

\- Application configuration.

\- Required monitoring configuration.



\## 5.4 Docker Compose



Separate development and production configurations will be maintained.



Container deployment must support:



\- Independent service updates.

\- Health monitoring.

\- Controlled restart policies.

\- Network isolation.

\- Persistent volumes.

\- Backup and recovery.



\---



\# 6. Data Architecture



\## 6.1 Unified Telemetry Model



Field-device data will be converted into a common telemetry structure.



Proposed example:



&#x20;   {

&#x20;     "gateway\_id": "unoq\_gateway\_01",

&#x20;     "device\_id": "esp32\_environment\_01",

&#x20;     "timestamp": "2026-12-10T10:00:00Z",

&#x20;     "protocol": "mqtt",

&#x20;     "data": {

&#x20;       "temperature": 28.5,

&#x20;       "humidity": 65.0

&#x20;     }

&#x20;   }



This is an illustrative proposed schema. The final version will be defined and version-controlled before field-device integration.



\## 6.2 Local Storage



InfluxDB:



\- Time-series telemetry.

\- Sensor measurements.

\- Historical measurements.



SQLite:



\- Device metadata.

\- Gateway configuration.

\- Local application records.

\- Command tracking where appropriate.



\## 6.3 Cloud Storage



DynamoDB:



\- Device metadata.

\- Latest device state.

\- Selected telemetry records.

\- Command and acknowledgement records.



The final DynamoDB partition and sort key design will be established during cloud implementation.



\---



\# 7. AWS Cloud Architecture



\## 7.1 AWS IoT Core



UNO Q will connect to AWS IoT Core using MQTT over TLS.



Authentication:



\- X.509 client certificate.

\- Corresponding private key.

\- AWS IoT certificate registration and activation.

\- Device-specific IoT policies.



\## 7.2 Rules Engine



The Rules Engine will route selected MQTT messages to AWS services.



Planned destinations include:



\- Lambda.

\- DynamoDB.



\## 7.3 AWS Lambda



Lambda will provide event-driven processing.



Planned functions:



\- Telemetry validation.

\- Data transformation.

\- Device-state updates.

\- Event processing.

\- Command-related processing where required.



\## 7.4 DynamoDB



DynamoDB will provide managed cloud persistence.



Data design will support device identification, latest-state retrieval and selected telemetry queries.



\## 7.5 EC2



EC2 will host the cloud application layer.



Planned components:



\- FastAPI backend.

\- Dashboard integration.

\- Device management APIs.

\- DynamoDB access through IAM instance roles.



AWS credentials and private keys must not be embedded in application source code.



\---



\# 8. Security Architecture



Security is a core architectural requirement.



\## 8.1 Cloud Authentication



UNO Q will authenticate with AWS IoT Core using X.509 mutual TLS.



\## 8.2 Authorization



AWS IoT policies will restrict:



\- MQTT publishing.

\- MQTT subscriptions.

\- MQTT topic access.

\- Device-specific permissions.



IAM policies will restrict AWS service access.



\## 8.3 Linux Administration



A dedicated Linux administration user will be created.



Planned capabilities:



\- SSH public-key authentication.

\- Sudo administration.

\- Controlled Docker management.

\- Restricted access to sensitive configuration.



The default system account will be retained until the new administration account has been tested.



\## 8.4 Container Security



Planned controls:



\- Least-privilege container execution.

\- Restricted container capabilities.

\- Limited exposed ports.

\- Persistent secret handling.

\- Controlled network access.

\- Image version management.

\- Container health monitoring.



\## 8.5 Credential Protection



The following must never be committed to GitHub:



\- Private keys.

\- AWS access keys.

\- Passwords.

\- Access tokens.

\- Wi-Fi credentials.

\- Production certificates containing sensitive private material.



\---



\# 9. Offline Operation and Reliability



The gateway should continue collecting and processing field data during internet outages.



Planned capabilities:



1\. Local field-device communication.

2\. Local MQTT messaging.

3\. Local data storage.

4\. Persistent telemetry buffering.

5\. Cloud reconnection handling.

6\. Store-and-forward synchronization.

7\. Duplicate handling.

8\. Command acknowledgement.

9\. Health monitoring.

10\. Controlled service recovery.



The final synchronization strategy will be implemented and tested during the edge-processing and cloud-integration stages.



\---



\# 10. Frontend and Backend Architecture



\## 10.1 Backend



FastAPI will provide application APIs.



Planned responsibilities:



\- Device management.

\- Gateway status.

\- Telemetry access.

\- Command management.

\- Cloud database access.

\- Application authentication and authorization.



\## 10.2 Frontend



The web dashboard will provide:



\- Device overview.

\- Gateway health.

\- Sensor telemetry.

\- Energy monitoring.

\- Relay control.

\- Protocol status.

\- Historical data.

\- Command status.



The final technology stack will be documented before implementation.



\---



\# 11. Development and Source Control



GitHub repository:



&#x20;   unoQ\_industrial\_edge\_gateway



Branches:



\- main: Stable releases.

\- develop: Integration branch.

\- Feature branches: Independent development.



AI-assisted development:



\- ChatGPT: Architecture, guidance and technical review.

\- Codex: Firmware development.

\- Antigravity: Frontend and backend development.



All significant changes will be reviewed and tested before integration.



\---



\# 12. Engineering Validation



The project will use separate validation stages.



\## Protocol Validation



\- MQTT connectivity.

\- Modbus register polling.

\- CAN frame reception.

\- UART communication.

\- I2C and SPI peripheral communication.



\## Gateway Validation



\- Device registration.

\- Data normalization.

\- Local processing.

\- Persistent storage.

\- Offline operation.



\## Cloud Validation



\- X.509 certificate authentication.

\- Mutual TLS connection.

\- IoT policy authorization.

\- Rules Engine execution.

\- Lambda invocation.

\- DynamoDB persistence.

\- EC2 application connectivity.



\## Deployment Validation



\- Docker Compose deployment.

\- Container health.

\- Independent service updates.

\- Persistent data recovery.

\- Controlled reboot recovery.



All verified results must have supporting test evidence.



\---



\# 13. Architecture Change Management



Architecture changes must be documented.



Significant decisions will be recorded under:



&#x20;   architecture/decisions/



Each decision record should include:



\- Decision ID.

\- Problem statement.

\- Proposed alternatives.

\- Selected approach.

\- Technical justification.

\- Consequences.

\- Implementation status.



API, MQTT topic, telemetry schema and register-map changes must be reviewed for compatibility.



\---



\# 14. Final Engineering Objective



The final system should demonstrate a complete industrial-style IoT gateway, from field-device hardware and firmware to edge processing, local infrastructure, secure cloud connectivity and remote application deployment.



The project must be reproducible by another engineer using the GitHub repository and its documentation.



\*\*Architecture principle:\*\*



Modular design. Independent services. Secure communication. Reliable data processing. Reproducible deployment. Verifiable engineering evidence.



