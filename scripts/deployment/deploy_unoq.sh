#!/usr/bin/env bash
# UNO Q Industrial Edge Gateway - Idempotent Stage 1 Deployment Script (Development-Only)
# Target platform: Debian 13 ARM64 (/home/arduino/unoq_edge_gateway)
#
# Development-only posture:
#   - Loopback-only host bindings (127.0.0.1) for Mosquitto, InfluxDB, Node-RED, and Dozzle
#   - InfluxDB 2.x initialized automatically with locally generated admin credentials & token
#   - Mosquitto (allow_anonymous true), Node-RED, and Dozzle run without application-level
#     authentication during initial development; auth, ACLs, and TLS are deferred to the
#     later security stage.
#
# Responsibilities:
#   A. System, Docker, Python, filesystem, and repository validation
#   B. Persistent bind-mount directory preparation via prepare_docker_dirs.py
#   C. Idempotent Compose .env generation/validation (InfluxDB credentials, chmod 600)
#   D. Staged pinned image pulls & gateway build with >= 700 MB root free-space guard
#   E. Compose validation, startup, health wait, and loopback/connectivity verification

set -euo pipefail
umask 077

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"

COMPOSE_DIR="${REPO_ROOT}/unoQ_docker/compose"
COMPOSE_FILE="${COMPOSE_DIR}/compose.yaml"
ENV_TEMPLATE="${COMPOSE_DIR}/.env.example"
ENV_FILE="${COMPOSE_DIR}/.env"

MOSQUITTO_CONF_FILE="${REPO_ROOT}/unoQ_docker/mosquitto/config/mosquitto.conf"
INFLUX_BOLT_FILE="${REPO_ROOT}/unoQ_docker/influxdb/data/influxd.bolt"

MIN_ROOT_FREE_MB=700
HEALTH_WAIT_TIMEOUT_SEC=150

PINNED_IMAGES=(
  "eclipse-mosquitto:2.0.22"
  "influxdb:2.7.12-alpine"
  "nodered/node-red:4.0.9"
  "amir20/dozzle:v8.14.12"
  "python:3.12.16-slim-bookworm"
)

CONTAINERS=(
  "unoq_mosquitto"
  "unoq_influxdb"
  "unoq_node_red"
  "unoq_dozzle"
  "unoq_gateway"
)

log_info() {
  printf '[INFO]  %s\n' "$*"
}

log_warn() {
  printf '[WARN]  %s\n' "$*" >&2
}

log_error() {
  printf '[ERROR] %s\n' "$*" >&2
}

die() {
  log_error "$*"
  exit 1
}

run_privileged() {
  if [ "$(id -u)" -eq 0 ]; then
    "$@"
  elif command -v sudo >/dev/null 2>&1; then
    sudo "$@"
  else
    die "Root privileges (or sudo) are required for: $*"
  fi
}

get_free_mb() {
  local path="$1"
  df -Pm "$path" | awk 'NR==2 {print $4}'
}

report_disk_state() {
  log_error "Root filesystem state:"
  df -h / >&2 || true
  log_error "Docker disk usage summary (no prune or deletion performed):"
  docker system df >&2 || true
}

require_root_free_space() {
  local stage_label="$1"
  local free_mb
  free_mb="$(get_free_mb /)"
  if [ -z "$free_mb" ] || ! [[ "$free_mb" =~ ^[0-9]+$ ]]; then
    die "Unable to determine root filesystem free space before ${stage_label}."
  fi
  log_info "Root free space before ${stage_label}: ${free_mb} MB (minimum required: ${MIN_ROOT_FREE_MB} MB)"
  if [ "$free_mb" -lt "$MIN_ROOT_FREE_MB" ]; then
    log_error "Root free space (${free_mb} MB) is below ${MIN_ROOT_FREE_MB} MB before ${stage_label}."
    log_error "Stopping without pruning or deleting any existing Docker images or build cache."
    report_disk_state
    exit 1
  fi
}

compose_cmd() {
  docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" "$@"
}

# ------------------------------------------------------------------------------
# A. System Validation
# ------------------------------------------------------------------------------
validate_system() {
  log_info "Step A: Validating system environment and repository layout..."

  local os_name arch_name
  os_name="$(uname -s)"
  arch_name="$(uname -m)"

  if [ "$os_name" != "Linux" ]; then
    die "Unsupported OS '${os_name}'. This deployment script targets Linux ARM64 (UNO Q)."
  fi

  case "$arch_name" in
    aarch64|arm64) ;;
    *)
      die "Unsupported architecture '${arch_name}'. Expected ARM64 (aarch64/arm64)."
      ;;
  esac
  log_info "Platform confirmed: ${os_name} (${arch_name})"

  command -v docker >/dev/null 2>&1 || die "Docker CLI is not installed. Do not auto-install Docker; verify UNO Q Docker Engine."
  if ! docker info >/dev/null 2>&1; then
    die "Current user '$(id -un)' cannot access Docker Engine or Docker daemon is not running."
  fi
  docker compose version >/dev/null 2>&1 || die "Docker Compose plugin is not available."
  command -v python3 >/dev/null 2>&1 || die "python3 is required but not installed."

  local docker_root
  docker_root="$(docker info --format '{{.DockerRootDir}}' 2>/dev/null || true)"
  if [ -n "$docker_root" ] && [ "$docker_root" != "/var/lib/docker" ]; then
    log_warn "DockerRootDir is '${docker_root}' (expected '/var/lib/docker'). Proceeding without modifying Docker config."
  else
    log_info "Docker Root Dir confirmed: ${docker_root:-/var/lib/docker}"
  fi

  local root_free_mb home_free_mb
  root_free_mb="$(get_free_mb /)"
  home_free_mb="$(get_free_mb "$HOME")"
  log_info "Filesystem free capacity: / = ${root_free_mb} MB, ${HOME} = ${home_free_mb} MB"
  if [ "$root_free_mb" -lt "$MIN_ROOT_FREE_MB" ]; then
    log_error "Insufficient root filesystem space (${root_free_mb} MB < ${MIN_ROOT_FREE_MB} MB)."
    report_disk_state
    exit 1
  fi

  local required_files=(
    "$COMPOSE_FILE"
    "$ENV_TEMPLATE"
    "${REPO_ROOT}/scripts/setup/prepare_docker_dirs.py"
    "$MOSQUITTO_CONF_FILE"
    "${REPO_ROOT}/unoQ_docker/gateway/Dockerfile"
    "${REPO_ROOT}/unoQ_gateway/app/core/main.py"
    "${REPO_ROOT}/unoQ_gateway/config/gateway.json"
  )
  local f
  for f in "${required_files[@]}"; do
    [ -f "$f" ] || die "Required repository file missing: ${f}"
  done

  log_info "Repository structure and Compose files validated."
}

# ------------------------------------------------------------------------------
# B. Prepare Persistent Directories
# ------------------------------------------------------------------------------
prepare_directories() {
  log_info "Step B: Preparing repository-relative persistent directories..."
  run_privileged python3 "${REPO_ROOT}/scripts/setup/prepare_docker_dirs.py" --apply-chown
}

# ------------------------------------------------------------------------------
# C. Generate/Validate .env (InfluxDB Credentials, Never Overwrites, No Secret Output)
# ------------------------------------------------------------------------------
ensure_env_file() {
  log_info "Step C: Validating or generating Compose .env (InfluxDB credentials & loopback bindings)..."

  python3 - "$ENV_TEMPLATE" "$ENV_FILE" "$INFLUX_BOLT_FILE" <<'PY'
import os
import secrets
import string
import sys
from pathlib import Path

env_template = Path(sys.argv[1])
env_file = Path(sys.argv[2])
influx_bolt = Path(sys.argv[3])

ALPHANUM = string.ascii_letters + string.digits

def rand_token(length: int) -> str:
    return "".join(secrets.choice(ALPHANUM) for _ in range(length))

def parse_kv(path: Path) -> dict[str, str]:
    data: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        data[k.strip()] = v.strip()
    return data

def write_atomic_secret(path: Path, content: str) -> None:
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except Exception:
        if tmp.exists():
            tmp.unlink()
        raise

required_env_keys = [
    "COMPOSE_PROJECT_NAME",
    "TZ",
    "MOSQUITTO_HOST_BIND",
    "MOSQUITTO_HOST_PORT",
    "INFLUXDB_HOST_BIND",
    "INFLUXDB_HOST_PORT",
    "NODERED_HOST_BIND",
    "NODERED_HOST_PORT",
    "DOZZLE_HOST_BIND",
    "DOZZLE_HOST_PORT",
    "INFLUXDB_INIT_USERNAME",
    "INFLUXDB_INIT_PASSWORD",
    "INFLUXDB_INIT_ORG",
    "INFLUXDB_INIT_BUCKET",
    "INFLUXDB_INIT_RETENTION",
    "INFLUXDB_INIT_ADMIN_TOKEN",
]

loopback_keys = [
    "MOSQUITTO_HOST_BIND",
    "INFLUXDB_HOST_BIND",
    "NODERED_HOST_BIND",
    "DOZZLE_HOST_BIND",
]

if env_file.exists():
    cfg = parse_kv(env_file)
    missing = [k for k in required_env_keys if not cfg.get(k)]
    placeholders = [k for k in required_env_keys if cfg.get(k, "").startswith("change_me")]
    if missing:
        print(f"ERROR: Existing .env is incomplete; missing/empty keys: {', '.join(missing)}", file=sys.stderr)
        sys.exit(1)
    if placeholders:
        print(f"ERROR: Existing .env contains unconfigured placeholders: {', '.join(placeholders)}", file=sys.stderr)
        sys.exit(1)
    if len(cfg["INFLUXDB_INIT_PASSWORD"]) < 8:
        print("ERROR: Existing .env INFLUXDB_INIT_PASSWORD must be at least 8 characters.", file=sys.stderr)
        sys.exit(1)
    non_loopback = [k for k in loopback_keys if cfg.get(k) != "127.0.0.1"]
    if non_loopback:
        print(
            f"ERROR: Development-only Stage 1 requires loopback (127.0.0.1) host bindings for: {', '.join(non_loopback)}",
            file=sys.stderr,
        )
        sys.exit(1)
    os.chmod(env_file, 0o600)
    print("[INFO]  Existing unoQ_docker/compose/.env validated and preserved.")
else:
    if influx_bolt.exists():
        print(
            "ERROR: InfluxDB data (influxd.bolt) already exists while .env is missing. "
            "Refusing to generate mismatched credentials; restore .env or back up/reset influxdb/data.",
            file=sys.stderr,
        )
        sys.exit(1)
    replacements = {
        "INFLUXDB_INIT_USERNAME": "unoq_admin",
        "INFLUXDB_INIT_PASSWORD": rand_token(32),
        "INFLUXDB_INIT_ADMIN_TOKEN": rand_token(64),
    }
    out_lines: list[str] = []
    for line in env_template.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, _ = line.split("=", 1)
            key = k.strip()
            if key in replacements:
                out_lines.append(f"{key}={replacements[key]}")
                continue
        out_lines.append(line)
    write_atomic_secret(env_file, "\n".join(out_lines) + "\n")
    print("[INFO]  Generated unoQ_docker/compose/.env from .env.example (mode 0600; secret values not logged).")
PY
}

# ------------------------------------------------------------------------------
# D. Controlled Staged Image Pulls (with >= 700 MB root free-space check)
# ------------------------------------------------------------------------------
pull_pinned_images() {
  log_info "Step D: Checking/pulling pinned ARM64-compatible Docker images..."
  local img
  for img in "${PINNED_IMAGES[@]}"; do
    require_root_free_space "pulling ${img}"
    if docker image inspect "$img" >/dev/null 2>&1; then
      log_info "Pinned image already present locally: ${img}"
    else
      log_info "Pulling pinned image: ${img}"
      docker pull "$img"
    fi
  done
}

# ------------------------------------------------------------------------------
# E. Compose Validation, Build, Startup, Health Wait, and Verification
# ------------------------------------------------------------------------------
deploy_and_verify() {
  log_info "Step E: Validating Docker Compose configuration..."
  compose_cmd config -q

  require_root_free_space "building gateway image"
  log_info "Building gateway image..."
  compose_cmd build gateway

  log_info "Starting all 5 Stage 1 development services (never using down -v)..."
  compose_cmd up -d --remove-orphans

  log_info "Waiting up to ${HEALTH_WAIT_TIMEOUT_SEC}s for all containers to report healthy..."
  local deadline=$(( $(date +%s) + HEALTH_WAIT_TIMEOUT_SEC ))
  local all_healthy=0

  while [ "$(date +%s)" -le "$deadline" ]; do
    all_healthy=1
    local c state health
    for c in "${CONTAINERS[@]}"; do
      state="$(docker inspect --format '{{.State.Status}}' "$c" 2>/dev/null || echo "missing")"
      health="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$c" 2>/dev/null || echo "unknown")"
      if [ "$state" = "exited" ] || [ "$state" = "dead" ] || [ "$health" = "unhealthy" ]; then
        log_error "Container '${c}' entered failed state (status=${state}, health=${health})."
        docker logs --tail 40 "$c" >&2 || true
        exit 1
      fi
      if [ "$state" != "running" ] || [ "$health" != "healthy" ]; then
        all_healthy=0
      fi
    done

    if [ "$all_healthy" -eq 1 ]; then
      break
    fi
    sleep 3
  done

  if [ "$all_healthy" -ne 1 ]; then
    log_error "Timed out waiting for all containers to become healthy."
    compose_cmd ps >&2 || true
    exit 1
  fi
  log_info "All 5 containers are running and healthy."

  verify_stack_runtime
}

verify_stack_runtime() {
  log_info "Verifying loopback bindings, persistence, and internal connectivity..."

  # 1. Mosquitto anonymous dev broker check (no -u/-P required)
  docker exec unoq_mosquitto mosquitto_sub -h 127.0.0.1 -p 1883 -t '$SYS/broker/uptime' -C 1 -W 3 >/dev/null \
    || die "Mosquitto anonymous loopback check failed."
  log_info "  [OK] Mosquitto healthy (development-only allow_anonymous=true on 127.0.0.1:11883)."

  # 2. InfluxDB ping and persistence file
  docker exec unoq_influxdb influx ping >/dev/null || die "InfluxDB ping failed."
  run_privileged test -f "$INFLUX_BOLT_FILE" || die "InfluxDB persistence database (influxd.bolt) missing."
  log_info "  [OK] InfluxDB healthy and persistent bolt store initialized."

  # 3. Node-RED HTTP 200 (auth disabled in initial dev stage)
  python3 - <<'PY'
import sys
import urllib.request

for name, url in (("Node-RED", "http://127.0.0.1:11880/"), ("Dozzle", "http://127.0.0.1:18080/")):
    r = urllib.request.urlopen(url, timeout=3)
    if r.status != 200:
        print(f"ERROR: {name} {url} returned HTTP {r.status}", file=sys.stderr)
        sys.exit(1)
PY
  log_info "  [OK] Node-RED and Dozzle reachable on loopback (development-only, auth disabled)."

  # 4. Gateway health, SQLite DB, and internal DNS/TCP connectivity to Mosquitto & InfluxDB
  docker exec unoq_gateway python -c "
import json, socket, urllib.request
r = urllib.request.urlopen('http://127.0.0.1:8090/health', timeout=3)
assert r.status == 200, r.status
data = json.loads(r.read().decode())
assert data.get('status') == 'ok', data
for host, port in (('mosquitto', 1883), ('influxdb', 8086)):
    with socket.create_connection((host, port), timeout=3):
        pass
" || die "Gateway health or internal network connectivity verification failed."
  test -f "${REPO_ROOT}/unoQ_gateway/data/gateway.db" || die "Gateway SQLite DB was not initialized."
  log_info "  [OK] Gateway healthy, SQLite initialized, and internal DNS/TCP to mosquitto & influxdb verified."

  # 5. Verify all host port bindings are strictly loopback (127.0.0.1) and gateway has no host ports
  python3 - <<'PY'
import json
import subprocess
import sys

expected_loopback = {
    "unoq_mosquitto": "127.0.0.1:11883",
    "unoq_influxdb": "127.0.0.1:18086",
    "unoq_node_red": "127.0.0.1:11880",
    "unoq_dozzle": "127.0.0.1:18080",
}

for name, expected in expected_loopback.items():
    out = subprocess.check_output(["docker", "inspect", "--format", "{{json .NetworkSettings.Ports}}", name], text=True)
    ports = json.loads(out)
    bindings = []
    for entries in (ports or {}).values():
        if entries:
            for item in entries:
                bindings.append(f"{item.get('HostIp')}:{item.get('HostPort')}")
    if bindings != [expected]:
        print(f"ERROR: Container {name} host bindings {bindings} != [{expected}]", file=sys.stderr)
        sys.exit(1)

gw_out = subprocess.check_output(["docker", "inspect", "--format", "{{json .NetworkSettings.Ports}}", "unoq_gateway"], text=True)
gw_ports = json.loads(gw_out) or {}
for entries in gw_ports.values():
    if entries:
        print(f"ERROR: unoq_gateway must not publish host ports, found: {gw_ports}", file=sys.stderr)
        sys.exit(1)
PY
  log_info "  [OK] All published ports are strictly loopback-only (127.0.0.1) and gateway is internal-only."
}

main() {
  log_info "Starting UNO Q Stage 1 deployment (development-only) from: ${REPO_ROOT}"
  validate_system
  prepare_directories
  ensure_env_file
  pull_pinned_images
  deploy_and_verify

  log_info "UNO Q Stage 1 development deployment completed successfully."
  log_info "Generated InfluxDB environment file (mode 0600, excluded from Git): ${ENV_FILE}"
}

main "$@"
