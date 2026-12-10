#!/usr/bin/env bash
# UNO Q Industrial Edge Gateway - Idempotent Stage 1 Deployment Script (UNO Q LAN Profile)
# Target platform: Debian 13 ARM64 (/home/arduino/unoq_edge_gateway)
#
# Development-only LAN posture:
#   - Binds all 5 Stage 1 services to the UNO Q LAN IP (192.168.68.129) on standard ports:
#       Mosquitto : 192.168.68.129:1883 -> 1883
#       InfluxDB  : 192.168.68.129:8086 -> 8086
#       Node-RED  : 192.168.68.129:1880 -> 1880
#       Dozzle    : 192.168.68.129:8080 -> 8080
#       Gateway   : 192.168.68.129:8090 -> 8090
#   - InfluxDB 2.x uses locally generated admin credentials & token (never overwritten).
#   - Mosquitto (allow_anonymous true), Node-RED, and Dozzle run without application-level
#     authentication during initial development; auth, ACLs, and TLS are deferred to the
#     later security stage.
#
# Responsibilities:
#   A. System, Docker, Python, filesystem, and repository validation
#   B. Persistent bind-mount directory preparation via prepare_docker_dirs.py
#   C. Idempotent UNO Q .env creation or safe migration to LAN profile (preserves InfluxDB creds)
#   D. LAN IP assignment validation & host port conflict checks (all 5 ports)
#   E. Staged pinned image pulls & gateway build with >= 700 MB root free-space guard
#   F. Compose validation, startup, health wait, and internal + LAN endpoint verification

set -euo pipefail
umask 077

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"

COMPOSE_DIR="${REPO_ROOT}/unoQ_docker/compose"
COMPOSE_FILE="${COMPOSE_DIR}/compose.yaml"
ENV_TEMPLATE_LOOPBACK="${COMPOSE_DIR}/.env.example"
ENV_TEMPLATE_UNOQ="${COMPOSE_DIR}/.env.unoq.example"
ENV_FILE="${COMPOSE_DIR}/.env"

MOSQUITTO_CONF_FILE="${REPO_ROOT}/unoQ_docker/mosquitto/config/mosquitto.conf"
INFLUX_BOLT_FILE="${REPO_ROOT}/unoQ_docker/influxdb/data/influxd.bolt"

UNOQ_LAN_IP="192.168.68.129"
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
    "$ENV_TEMPLATE_LOOPBACK"
    "$ENV_TEMPLATE_UNOQ"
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
# C. Create or Safely Migrate .env to UNO Q LAN Profile (Preserves InfluxDB Creds)
# ------------------------------------------------------------------------------
ensure_env_file() {
  log_info "Step C: Configuring or migrating Compose .env for UNO Q LAN profile (${UNOQ_LAN_IP})..."

  python3 - "$ENV_TEMPLATE_UNOQ" "$ENV_FILE" "$INFLUX_BOLT_FILE" "$UNOQ_LAN_IP" <<'PY'
import os
import secrets
import string
import sys
from pathlib import Path

env_template = Path(sys.argv[1])
env_file = Path(sys.argv[2])
influx_bolt = Path(sys.argv[3])
lan_ip = sys.argv[4]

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

required_influx_keys = [
    "COMPOSE_PROJECT_NAME",
    "TZ",
    "INFLUXDB_INIT_USERNAME",
    "INFLUXDB_INIT_PASSWORD",
    "INFLUXDB_INIT_ORG",
    "INFLUXDB_INIT_BUCKET",
    "INFLUXDB_INIT_RETENTION",
    "INFLUXDB_INIT_ADMIN_TOKEN",
]

lan_bindings = {
    "MOSQUITTO_HOST_BIND": lan_ip,
    "MOSQUITTO_HOST_PORT": "1883",
    "INFLUXDB_HOST_BIND": lan_ip,
    "INFLUXDB_HOST_PORT": "8086",
    "NODERED_HOST_BIND": lan_ip,
    "NODERED_HOST_PORT": "1880",
    "DOZZLE_HOST_BIND": lan_ip,
    "DOZZLE_HOST_PORT": "8080",
    "GATEWAY_HOST_BIND": lan_ip,
    "GATEWAY_HOST_PORT": "8090",
}

legacy_loopback_defaults = {
    "MOSQUITTO_HOST_BIND": "127.0.0.1",
    "MOSQUITTO_HOST_PORT": "11883",
    "INFLUXDB_HOST_BIND": "127.0.0.1",
    "INFLUXDB_HOST_PORT": "18086",
    "NODERED_HOST_BIND": "127.0.0.1",
    "NODERED_HOST_PORT": "11880",
    "DOZZLE_HOST_BIND": "127.0.0.1",
    "DOZZLE_HOST_PORT": "18080",
    "GATEWAY_HOST_BIND": "127.0.0.1",
    "GATEWAY_HOST_PORT": "18090",
}

if env_file.exists():
    cfg = parse_kv(env_file)
    missing = [k for k in required_influx_keys if not cfg.get(k)]
    placeholders = [k for k in required_influx_keys if cfg.get(k, "").startswith("change_me")]
    if missing:
        print(f"ERROR: Existing .env is incomplete; missing/empty keys: {', '.join(missing)}", file=sys.stderr)
        sys.exit(1)
    if placeholders:
        print(f"ERROR: Existing .env contains unconfigured placeholders: {', '.join(placeholders)}", file=sys.stderr)
        sys.exit(1)
    if len(cfg["INFLUXDB_INIT_PASSWORD"]) < 8:
        print("ERROR: Existing .env INFLUXDB_INIT_PASSWORD must be at least 8 characters.", file=sys.stderr)
        sys.exit(1)

    migrated = False
    updates: dict[str, str] = {}
    for k, target_val in lan_bindings.items():
        cur_val = cfg.get(k, "")
        if not cur_val or cur_val == legacy_loopback_defaults.get(k):
            if cur_val != target_val:
                updates[k] = target_val
                migrated = True

    if migrated:
        raw_lines = env_file.read_text(encoding="utf-8").splitlines()
        seen_keys: set[str] = set()
        new_lines: list[str] = []
        for line in raw_lines:
            if "=" in line and not line.lstrip().startswith("#"):
                k, _ = line.split("=", 1)
                key = k.strip()
                seen_keys.add(key)
                if key in updates:
                    new_lines.append(f"{key}={updates[key]}")
                    continue
            new_lines.append(line)

        missing_new_keys = [k for k in lan_bindings if k not in seen_keys]
        if missing_new_keys:
            new_lines.append("")
            new_lines.append("# UNO Q LAN Gateway Binding (migrated)")
            for k in missing_new_keys:
                new_lines.append(f"{k}={lan_bindings[k]}")

        write_atomic_secret(env_file, "\n".join(new_lines) + "\n")
        print("[INFO]  Migrated unoQ_docker/compose/.env host bindings to UNO Q LAN profile (InfluxDB credentials preserved).")
    else:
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
    print("[INFO]  Generated unoQ_docker/compose/.env from .env.unoq.example (mode 0600; secret values not logged).")
PY
}

# ------------------------------------------------------------------------------
# D. Validate Configured LAN IP Assignment & Host Port Availability
# ------------------------------------------------------------------------------
validate_lan_ip_assigned() {
  log_info "Step C0: Verifying UNO Q LAN IP (${UNOQ_LAN_IP}) is assigned to this host..."
  python3 - "$UNOQ_LAN_IP" <<'PY'
import shutil
import socket
import subprocess
import sys

ip_addr = sys.argv[1]
sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
try:
    sock.bind((ip_addr, 0))
except OSError as exc:
    print(
        f"ERROR: Target UNO Q LAN IP '{ip_addr}' is NOT assigned to any local interface on this host ({exc}).",
        file=sys.stderr,
    )
    if shutil.which("ip"):
        addrs = subprocess.run(["ip", "-4", "-o", "addr", "show"], capture_output=True, text=True)
        if addrs.stdout.strip():
            print("Assigned IPv4 addresses on this host:", file=sys.stderr)
            print(addrs.stdout.strip(), file=sys.stderr)
    sys.exit(1)
finally:
    sock.close()
print(f"[INFO]  Confirmed LAN IP {ip_addr} is assigned to this host.")
PY
}

validate_lan_ip_and_ports() {
  log_info "Step D: Validating UNO Q LAN IP assignment and checking host ports for conflicts..."

  python3 - "$ENV_FILE" "$UNOQ_LAN_IP" <<'PY'
import json
import shutil
import socket
import subprocess
import sys
from pathlib import Path

env_file = Path(sys.argv[1])
expected_lan_ip = sys.argv[2]

cfg: dict[str, str] = {}
for raw in env_file.read_text(encoding="utf-8").splitlines():
    line = raw.strip()
    if not line or line.startswith("#") or "=" not in line:
        continue
    k, v = line.split("=", 1)
    cfg[k.strip()] = v.strip()

services = [
    ("mosquitto", "unoq_mosquitto", "MOSQUITTO_HOST_BIND", "MOSQUITTO_HOST_PORT", "1883"),
    ("influxdb", "unoq_influxdb", "INFLUXDB_HOST_BIND", "INFLUXDB_HOST_PORT", "8086"),
    ("node_red", "unoq_node_red", "NODERED_HOST_BIND", "NODERED_HOST_PORT", "1880"),
    ("dozzle", "unoq_dozzle", "DOZZLE_HOST_BIND", "DOZZLE_HOST_PORT", "8080"),
    ("gateway", "unoq_gateway", "GATEWAY_HOST_BIND", "GATEWAY_HOST_PORT", "8090"),
]

# 1. Validate configured bindings match expected LAN IP and valid integer ports
bind_ips: set[str] = set()
targets: list[tuple[str, str, str, int]] = []
for svc, cname, bind_key, port_key, default_port in services:
    bind_ip = cfg.get(bind_key, "")
    port_str = cfg.get(port_key, "")
    if not bind_ip or not port_str:
        print(f"ERROR: Missing {bind_key} or {port_key} in {env_file}.", file=sys.stderr)
        sys.exit(1)
    if bind_ip == "0.0.0.0":
        print(f"ERROR: {bind_key} must not be 0.0.0.0; expected {expected_lan_ip}.", file=sys.stderr)
        sys.exit(1)
    if bind_ip != expected_lan_ip:
        print(
            f"ERROR: {bind_key} is '{bind_ip}', expected UNO Q LAN IP '{expected_lan_ip}'.",
            file=sys.stderr,
        )
        sys.exit(1)
    try:
        port_num = int(port_str)
        if not (1 <= port_num <= 65535):
            raise ValueError()
    except ValueError:
        print(f"ERROR: Invalid port '{port_str}' for {port_key}.", file=sys.stderr)
        sys.exit(1)
    bind_ips.add(bind_ip)
    targets.append((svc, cname, bind_ip, port_num))

# 2. Verify that expected_lan_ip is actually assigned to this host
for ip_addr in sorted(bind_ips):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind((ip_addr, 0))
    except OSError as exc:
        print(
            f"ERROR: Configured LAN IP '{ip_addr}' is NOT assigned to any local interface on this host ({exc}).",
            file=sys.stderr,
        )
        if shutil.which("ip"):
            addrs = subprocess.run(["ip", "-4", "-o", "addr", "show"], capture_output=True, text=True)
            if addrs.stdout.strip():
                print("Assigned IPv4 addresses on this host:", file=sys.stderr)
                print(addrs.stdout.strip(), file=sys.stderr)
        sys.exit(1)
    finally:
        sock.close()
print(f"[INFO]  Confirmed LAN IP {expected_lan_ip} is assigned to this host.")

# 3. Check each host port for conflicts (allowing existing running unoq_* container if already bound to same ip:port)
def container_owns_binding(cname: str, ip_addr: str, port_num: int) -> bool:
    res = subprocess.run(
        ["docker", "inspect", "--format", "{{.State.Running}} {{json .NetworkSettings.Ports}}", cname],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        return False
    parts = res.stdout.strip().split(" ", 1)
    if len(parts) != 2 or parts[0] != "true":
        return False
    ports_map = json.loads(parts[1]) or {}
    for entries in ports_map.values():
        if entries:
            for item in entries:
                if item.get("HostIp") == ip_addr and str(item.get("HostPort")) == str(port_num):
                    return True
    return False

conflicts: list[str] = []
for svc, cname, ip_addr, port_num in targets:
    if container_owns_binding(cname, ip_addr, port_num):
        print(f"[INFO]  Port {ip_addr}:{port_num} already bound by running project container {cname}.")
        continue

    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        probe.bind((ip_addr, port_num))
    except OSError as exc:
        conflicts.append(f"{svc} ({ip_addr}:{port_num}) -> {exc}")
    finally:
        probe.close()

if conflicts:
    print("ERROR: Host port conflict(s) detected on UNO Q:", file=sys.stderr)
    for item in conflicts:
        print(f"  - {item}", file=sys.stderr)
    if shutil.which("ss"):
        ss_out = subprocess.run(["ss", "-tuln"], capture_output=True, text=True)
        if ss_out.stdout.strip():
            print("Current listening sockets (ss -tuln):", file=sys.stderr)
            print(ss_out.stdout.strip(), file=sys.stderr)
    sys.exit(1)

print("[INFO]  All 5 requested UNO Q LAN ports (1883, 8086, 1880, 8080, 8090) are available.")
PY
}

# ------------------------------------------------------------------------------
# E. Controlled Staged Image Pulls (with >= 700 MB root free-space check)
# ------------------------------------------------------------------------------
pull_pinned_images() {
  log_info "Step E: Checking/pulling pinned ARM64-compatible Docker images..."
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
# F. Compose Validation, Build, Startup, Health Wait, and Verification
# ------------------------------------------------------------------------------
deploy_and_verify() {
  log_info "Step F: Validating Docker Compose configuration..."
  compose_cmd config -q

  require_root_free_space "building gateway image"
  log_info "Building gateway image..."
  compose_cmd build gateway

  log_info "Starting/reconciling Stage 1 services on ${UNOQ_LAN_IP} (never using down -v)..."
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
  log_info "Verifying UNO Q LAN bindings, persistence, and internal/external connectivity..."

  # 1. Mosquitto anonymous dev broker check (no -u/-P required)
  docker exec unoq_mosquitto mosquitto_sub -h 127.0.0.1 -p 1883 -t '$SYS/broker/uptime' -C 1 -W 3 >/dev/null \
    || die "Mosquitto anonymous check failed."
  log_info "  [OK] Mosquitto healthy (allow_anonymous=true on ${UNOQ_LAN_IP}:1883)."

  # 2. InfluxDB ping and persistence file
  docker exec unoq_influxdb influx ping >/dev/null || die "InfluxDB ping failed."
  run_privileged test -f "$INFLUX_BOLT_FILE" || die "InfluxDB persistence database (influxd.bolt) missing."
  log_info "  [OK] InfluxDB healthy and persistent bolt store initialized."

  # 3. Node-RED, Dozzle, and Gateway HTTP checks via LAN-bound host mappings + internal Gateway check
  python3 - "$ENV_FILE" <<'PY'
import json
import socket
import subprocess
import sys
import urllib.request
from pathlib import Path

cfg: dict[str, str] = {}
for raw in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines():
    line = raw.strip()
    if not line or line.startswith("#") or "=" not in line:
        continue
    k, v = line.split("=", 1)
    cfg[k.strip()] = v.strip()

nr_url = f"http://{cfg['NODERED_HOST_BIND']}:{cfg['NODERED_HOST_PORT']}/"
dz_url = f"http://{cfg['DOZZLE_HOST_BIND']}:{cfg['DOZZLE_HOST_PORT']}/"
gw_url = f"http://{cfg['GATEWAY_HOST_BIND']}:{cfg['GATEWAY_HOST_PORT']}/health"

for name, url in (("Node-RED", nr_url), ("Dozzle", dz_url)):
    r = urllib.request.urlopen(url, timeout=4)
    if r.status != 200:
        print(f"ERROR: {name} {url} returned HTTP {r.status}", file=sys.stderr)
        sys.exit(1)

r_gw = urllib.request.urlopen(gw_url, timeout=4)
if r_gw.status != 200:
    print(f"ERROR: Gateway {gw_url} returned HTTP {r_gw.status}", file=sys.stderr)
    sys.exit(1)
gw_payload = json.loads(r_gw.read().decode("utf-8"))
if gw_payload.get("status") != "ok":
    print(f"ERROR: Unexpected Gateway health payload: {gw_payload}", file=sys.stderr)
    sys.exit(1)

# Also verify LAN-bound InfluxDB TCP port is listening
with socket.create_connection((cfg["INFLUXDB_HOST_BIND"], int(cfg["INFLUXDB_HOST_PORT"])), timeout=3):
    pass

# Verify exact Docker inspect port bindings match .env
expected_bindings = {
    "unoq_mosquitto": [f"{cfg['MOSQUITTO_HOST_BIND']}:{cfg['MOSQUITTO_HOST_PORT']}"],
    "unoq_influxdb": [f"{cfg['INFLUXDB_HOST_BIND']}:{cfg['INFLUXDB_HOST_PORT']}"],
    "unoq_node_red": [f"{cfg['NODERED_HOST_BIND']}:{cfg['NODERED_HOST_PORT']}"],
    "unoq_dozzle": [f"{cfg['DOZZLE_HOST_BIND']}:{cfg['DOZZLE_HOST_PORT']}"],
    "unoq_gateway": [f"{cfg['GATEWAY_HOST_BIND']}:{cfg['GATEWAY_HOST_PORT']}"],
}
for cname, exp in expected_bindings.items():
    out = subprocess.check_output(["docker", "inspect", "--format", "{{json .NetworkSettings.Ports}}", cname], text=True)
    ports = json.loads(out) or {}
    actual = [f"{item.get('HostIp')}:{item.get('HostPort')}" for entries in ports.values() if entries for item in entries]
    if actual != exp:
        print(f"ERROR: Container {cname} host bindings {actual} != {exp}", file=sys.stderr)
        sys.exit(1)
PY
  log_info "  [OK] Node-RED, Dozzle, and Gateway /health reachable via ${UNOQ_LAN_IP} host bindings."

  # 4. Internal Gateway health, SQLite DB, and Docker DNS/TCP to mosquitto & influxdb
  docker exec unoq_gateway python -c "
import json, socket, urllib.request
r = urllib.request.urlopen('http://127.0.0.1:8090/health', timeout=3)
assert r.status == 200, r.status
data = json.loads(r.read().decode())
assert data.get('status') == 'ok', data
for host, port in (('mosquitto', 1883), ('influxdb', 8086)):
    with socket.create_connection((host, port), timeout=3):
        pass
" || die "Gateway internal health or network connectivity verification failed."
  test -f "${REPO_ROOT}/unoQ_gateway/data/gateway.db" || die "Gateway SQLite DB was not initialized."
  log_info "  [OK] Gateway internal /health, SQLite DB, and Docker DNS/TCP to mosquitto & influxdb verified."
}

main() {
  log_info "Starting UNO Q Stage 1 deployment (LAN profile ${UNOQ_LAN_IP}) from: ${REPO_ROOT}"
  validate_system
  prepare_directories
  validate_lan_ip_assigned
  ensure_env_file
  validate_lan_ip_and_ports
  pull_pinned_images
  deploy_and_verify

  log_info "UNO Q Stage 1 LAN deployment completed successfully."
  log_info "Environment file (mode 0600, excluded from Git): ${ENV_FILE}"
}

main "$@"
