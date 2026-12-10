\# AI-Assisted Development Policy



\*\*Project:\*\* Industrial IoT Edge Gateway using Arduino UNO Q  

\*\*Document:\*\* AI-Assisted Development Policy  

\*\*Version:\*\* 0.1  

\*\*Status:\*\* PROPOSED



\## 1. Purpose



This document describes how AI-assisted development tools are used during the design, implementation, testing, documentation and maintenance of this project.



The objective is to use AI tools as engineering assistants while ensuring that the project owner understands, validates and can maintain the complete implementation.



AI-generated output is not automatically considered correct or production-ready.



\## 2. AI Tools and Responsibilities



\### 2.1 ChatGPT



Primary responsibilities:



\- System architecture and technical planning.

\- Protocol selection and integration guidance.

\- AWS IoT Core architecture and configuration guidance.

\- IAM and IoT policy design assistance.

\- Technical explanations and troubleshooting.

\- Code and configuration review.

\- Documentation structure and technical review.

\- Security, reliability and deployment recommendations.



\### 2.2 Codex



Primary responsibilities:



\- UNO Q firmware and hardware-interface development.

\- Arduino Bridge integration.

\- Embedded software implementation.

\- Code refactoring and debugging.

\- Firmware testing assistance.

\- Review of hardware-related implementation changes.



\### 2.3 Antigravity



Primary responsibilities:



\- Backend application development.

\- Frontend application development.

\- API integration.

\- Dashboard implementation.

\- UI improvements and application-level testing.



Tool responsibilities may evolve as project requirements change. Significant changes should be documented.



\## 3. Engineering Ownership



The project owner is responsible for:



\- Understanding the system architecture.

\- Reviewing proposed implementation changes.

\- Understanding the purpose of modules and interfaces.

\- Validating generated code and configuration.

\- Performing practical hardware and software tests.

\- Reviewing security and access-control decisions.

\- Maintaining the Git repository.

\- Approving changes before integration into the main project.



AI tools assist with implementation and analysis. They do not replace engineering responsibility.



\## 4. Development and Validation Workflow



The expected workflow is:



1\. Define the engineering requirement.

2\. Discuss and document the proposed design.

3\. Review the proposed implementation approach.

4\. Implement the change using the appropriate development tool.

5\. Inspect the generated code and configuration.

6\. Test the implementation.

7\. Record test results and known limitations.

8\. Commit validated changes to the appropriate Git branch.

9\. Merge changes into the integration branch when ready.



Unverified features must not be described as fully implemented or production-ready.



\## 5. Code and Configuration Review



AI-assisted code must be reviewed for:



\- Functional correctness.

\- Error handling.

\- Security implications.

\- Resource usage.

\- Reliability and recovery behavior.

\- Compatibility with the UNO Q ARM64 environment.

\- Compatibility with the STM32 and Qualcomm MPU architecture.

\- Maintainability and modularity.

\- Compliance with documented interface contracts.



Credentials, private keys, certificates containing private material and other secrets must never be committed to Git.



\## 6. Testing and Evidence



Implementation status should be supported by appropriate evidence, such as:



\- Build and compilation results.

\- Unit and integration test results.

\- Hardware communication tests.

\- MQTT message exchange tests.

\- Modbus and CAN communication tests.

\- Docker container health and service tests.

\- AWS IoT Core connectivity and authorization tests.

\- Security and recovery tests.



Test reports should identify the test environment, expected result, actual result and any limitations.



\## 7. Git and Change Management



GitHub is the authoritative project source and version history.



\- `main` contains stable project releases.

\- `develop` is the integration branch.

\- Feature branches isolate individual development tasks.

\- Changes should be reviewed and tested before merging.

\- Important architectural decisions should be recorded in `architecture/decisions/`.

\- Project documentation should be updated when implementation or architecture changes.



Personal terminal transcripts are maintained separately and excluded from the Git repository.



\## 8. Transparency



This project is developed with assistance from AI tools.



The project owner is responsible for understanding, validating, demonstrating and maintaining the resulting implementation.



The use of AI assistance will be disclosed honestly in project documentation and during technical discussions when relevant.



\## 9. Completion Criteria



A feature should be marked `VERIFIED` only after its expected behavior has been tested and supporting evidence has been recorded.



The following statuses are used throughout the project:



\- `PLANNED` — designed or identified, but implementation has not started.

\- `IN\_PROGRESS` — implementation is underway.

\- `IMPLEMENTED` — implementation is complete but verification may still be pending.

\- `VERIFIED` — implementation has passed its defined tests.



\---



\*\*Document maintenance:\*\* Update this document when the AI-assisted development workflow or tool responsibilities materially change.

