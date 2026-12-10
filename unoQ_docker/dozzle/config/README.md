# Dozzle Configuration & Security Notes (Development-Only)

> **Development-only posture:** During initial Stage 1 LAN connectivity testing, Dozzle (`amir20/dozzle:v8.14.12`) runs **without application-level authentication** on `192.168.68.129:8080 -> 8080` on UNO Q (and `127.0.0.1:18080 -> 8080` on Windows local dev). Application authentication, ACLs, and TLS across the stack will be implemented in a later security stage before production or untrusted-network use.

Current runtime settings:

- `DOZZLE_NO_ANALYTICS=true`
- `DOZZLE_ENABLE_ACTIONS=false`
- `DOZZLE_ENABLE_SHELL=false`
- Persistent UI preferences stored in `unoQ_docker/dozzle/data` (`/data`)

## Docker Socket Justification & Security Implications

Dozzle mounts `/var/run/docker.sock:/var/run/docker.sock:ro` because single-node Docker log streaming and container health inspection require direct read access to the local Docker Engine API.

**Security implications:** Even when mounted read-only (`:ro`), `/var/run/docker.sock` allows reading Docker API metadata, container logs, and container environment variables (including `.env`-injected InfluxDB credentials). Because Dozzle has no application login during this trusted-LAN development phase:

1. Anyone on the reachable LAN (`192.168.68.x`) can view container logs and Docker metadata at `http://192.168.68.129:8080`.
2. **Never** expose this port or any Stage 1 service to the public Internet or router port forwarding.
3. Container lifecycle actions and interactive web shell access remain disabled (`DOZZLE_ENABLE_ACTIONS=false`, `DOZZLE_ENABLE_SHELL=false`).
4. Dozzle application authentication and TLS/access controls will be enabled in the later security stage.
