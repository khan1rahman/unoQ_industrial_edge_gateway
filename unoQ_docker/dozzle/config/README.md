# Dozzle Configuration & Security Notes (Development-Only)

> **Development-only posture:** During initial Stage 1 development, Dozzle (`amir20/dozzle:v8.14.12`) runs **without application-level authentication** and is restricted strictly to loopback (`127.0.0.1:18080 -> 8080`). Application authentication, ACLs, and TLS across the stack will be implemented in a later security stage before any LAN exposure.

Current runtime settings:

- `DOZZLE_NO_ANALYTICS=true`
- `DOZZLE_ENABLE_ACTIONS=false`
- `DOZZLE_ENABLE_SHELL=false`
- Persistent UI preferences stored in `unoQ_docker/dozzle/data` (`/data`)

## Docker Socket Justification & Security Implications

Dozzle mounts `/var/run/docker.sock:/var/run/docker.sock:ro` because single-node Docker log streaming and container health inspection require direct read access to the local Docker Engine API.

**Security implications:** Even when mounted read-only (`:ro`), `/var/run/docker.sock` allows reading Docker API metadata, container logs, and container environment variables (including `.env`-injected InfluxDB credentials). Therefore:

1. Dozzle must remain bound strictly to `127.0.0.1:18080` and must **never** be bound to `0.0.0.0` or the UNO Q Wi-Fi/LAN address.
2. Remote operator access must use an authenticated SSH local port forward (`ssh -L 18080:127.0.0.1:18080 arduino@<unoq-ip>`).
3. Container lifecycle actions and interactive web shell access remain disabled (`DOZZLE_ENABLE_ACTIONS=false`, `DOZZLE_ENABLE_SHELL=false`).
4. Dozzle application authentication (`users.yml`) will be enabled in the later security stage.
