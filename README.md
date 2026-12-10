\# UNO Q Industrial Edge Gateway



\*\*An industrial-style, modular IoT edge gateway built using Arduino UNO Q, ESP32 field devices, industrial communication protocols and AWS cloud services.\*\*



\*\*Project status:\*\* IN PROGRESS  

\*\*Repository:\*\* `unoQ\_industrial\_edge\_gateway`  

\*\*Default branch:\*\* `main`  

\*\*Integration branch:\*\* `develop`



\---



\## 1. Project Overview



This project aims to design and develop a modular Industrial IoT Edge Gateway using the Arduino UNO Q as the central edge computing platform.



The gateway will collect data from distributed field devices, communicate through multiple industrial and IoT protocols, perform local processing, store data locally, and securely synchronize telemetry and commands with AWS cloud infrastructure.



The architecture is designed around modular services, containerized deployment, independent software components and secure communication.



The project will demonstrate the complete development lifecycle, from field-device firmware and hardware integration to edge computing, cloud deployment, cybersecurity and operational monitoring.



\## 2. Project Objectives



\- Develop an industrial-style edge gateway using Arduino UNO Q.

\- Integrate distributed ESP32 and ESP8266 field devices.

\- Implement MQTT, Modbus RTU, CAN, UART, I2C and SPI communication.

\- Develop protocol adapters and a unified telemetry data model.

\- Implement local data processing and offline operation.

\- Deploy independent services using Docker and Docker Compose.

\- Establish secure communication with AWS IoT Core using X.509 mutual TLS.

\- Implement AWS Rules Engine, Lambda, DynamoDB and EC2 integration.

\- Develop a remote monitoring and device-management application.

\- Provide reproducible deployment and testing documentation.



\## 3. System Architecture



\### Field Device Layer

\- ESP32 environmental monitoring devices.

\- ESP32 energy monitoring device using PZEM-004T.

\- ESP32 Modbus RTU slave.

\- ESP32 CAN communication node.

\- ESP12F four-channel relay controller.

\- Additional sensor and actuator interfaces.



\### Edge Gateway Layer

\- Arduino UNO Q.

\- Qualcomm MPU running Debian Linux.

\- STM32U585 microcontroller.

\- Arduino Bridge communication.

\- Python-based gateway application.

\- Protocol adapters and data normalization.

\- Local device management and processing.



\### Local Infrastructure Layer

\- Docker Engine.

\- Docker Compose.

\- Mosquitto MQTT broker.

\- InfluxDB.

\- SQLite persistent application databases.

\- Node-RED.

\- Dozzle container log monitoring.

\- FastAPI backend.

\- Web frontend.



\### Cloud Layer

\- AWS IoT Core.

\- AWS IoT Rules Engine.

\- AWS Lambda.

\- Amazon DynamoDB.

\- Amazon EC2.

\- IAM-based service permissions.



\## 4. Communication Protocols



| Protocol | Intended application |

|---|---|

| MQTT | Field-device telemetry and command communication |

| Modbus RTU | Industrial device and register communication |

| CAN | CAN frame acquisition and device integration |

| UART | Serial communication |

| I2C | Sensors and peripheral devices |

| SPI | Hardware peripheral integration |

| HTTP/REST | Backend and application APIs |

| Wi-Fi | Wireless field-device and network connectivity |



\## 5. Security Architecture



Security is a core design requirement.



Planned security capabilities include:



\- X.509 device certificates.

\- Mutual TLS authentication with AWS IoT Core.

\- Device-specific AWS IoT policies.

\- Least-privilege IAM permissions.

\- Secure MQTT communication.

\- SSH public-key authentication for Linux administration.

\- Controlled container privileges and network isolation.

\- Secret and certificate protection.

\- Secure command authorization and acknowledgement.

\- Logging and security event monitoring.



Private keys, credentials and access tokens will never be committed to the public repository.



\## 6. Development and Deployment Approach



The project follows a modular architecture.



Independently deployable services will be containerized and managed using Docker Compose.



Changes to one service should not unnecessarily affect other services.



Firmware, gateway software, backend, frontend and cloud integration will be maintained in separate project modules with documented interfaces.



\### Development Tools



| Tool | Responsibility |

|---|---|

| ChatGPT | Architecture, engineering guidance, troubleshooting and code review |

| Codex | Embedded firmware development |

| Antigravity | Backend and frontend development |

| GitHub | Source control, project history and collaboration |

| Docker | Containerization |

| AWS | Cloud infrastructure and deployment |



All AI-assisted changes will be reviewed and validated before integration.



\## 7. Development Roadmap



| Stage | Development area | Initial status |

|---|---|---|

| 0 | Project architecture and repository foundation | IN\_PROGRESS |

| 1 | UNO Q gateway foundation | PLANNED |

| 2 | MQTT field-device integration | PLANNED |

| 3 | Modbus RTU integration | PLANNED |

| 4 | CAN bus integration | PLANNED |

| 5 | Additional hardware interfaces | PLANNED |

| 6 | Edge processing and local storage | PLANNED |

| 7 | AWS IoT Core and mutual TLS | PLANNED |

| 8 | AWS Rules Engine, Lambda and DynamoDB | PLANNED |

| 9 | EC2 application deployment | PLANNED |

| 10 | Bidirectional communication | PLANNED |

| 11 | Reliability and security validation | PLANNED |

| 12 | Portfolio release and documentation | PLANNED |



\## 8. Repository Organization



The repository separates the gateway application, hardware interfaces, field firmware, Docker deployment, AWS integration, backend, frontend, documentation and tests.



See:



`architecture/PROJECT\_DIRECTORY\_STRUCTURE.md`



\## 9. Engineering Documentation



The project will maintain:



\- System architecture diagrams.

\- Hardware connection diagrams.

\- Protocol specifications.

\- API and MQTT topic definitions.

\- AWS architecture and policy documentation.

\- Docker deployment instructions.

\- Installation and configuration guides.

\- Test reports and terminal evidence.

\- Troubleshooting records.

\- Release notes.



\## 10. Project Philosophy



The objective is to build a working, reproducible industrial IoT edge gateway rather than a collection of disconnected demonstrations.



Every major module should have a defined responsibility, documented interface, independent deployment strategy and verifiable test results.



The final repository should enable another engineer to understand, clone, configure, deploy and test the system.



\---



\*\*Development principle:\*\* Design deliberately. Implement incrementally. Test independently. Integrate systematically. Document actual results.

