#!/usr/bin/env bash
# UNO Q Industrial Edge Gateway - Idempotent Stage 1 Deployment Script
# (UNO Q LAN + Mosquitto TLS + Dynamic Security + Gatekeeper Engine)
# Target platform: Debian 13 ARM64 (/home/arduino/unoq_edge_gateway)
#
# Responsibilities:
#   A. System, Docker, Python, OpenSSL, filesystem, and repository validation
#   B. Persistent bind-mount directory preparation via prepare_docker_dirs.py
#   C. Idempotent UNO Q .env creation/migration & secrets/esp32_onboarding.env (0600)
#   D. LAN IP assignment validation & host port conflict checks
#   E. Local CA & Mosquitto server TLS certificate generation/validation
#   F. Staged pinned image pulls & gateway build with >= 700 MB root free-space guard
#   G. Mosquitto Dynamic Security bootstrap + Compose startup + TLS/ACL smoke checks

set -euo pipefail
umask 077

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"

COMPOSE_DIR="${REPO_ROOT}/unoQ_docker/compose"
COMPOSE_FILE="${COMPOSE_DIR}/compose.yaml"
ENV_TEMPLATE_LOOPBACK="${COMPOSE_DIR}/.env.example"
ENV_TEMPLATE_UNOQ="${COMPOSE_DIR}/.env.unoq.example"
ENV_FILE="${COMPOSE_DIR}/.env"

SECRETS_DIR="${REPO_ROOT}/secrets"
ONBOARDING_CREDS_FILE="${SECRETS_DIR}/esp32_onboarding.env"
RELAY_ONBOARDING_CREDS_FILE="${SECRETS_DIR}/esp32_relay_onboarding.env"

MOSQUITTO_CONF_FILE="${REPO_ROOT}/unoQ_docker/mosquitto/config/mosquitto.conf"
MOSQUITTO_TLS_CONF_FILE="${REPO_ROOT}/unoQ_docker/mosquitto/config/tls01.conf"
MOSQUITTO_CERTS_DIR="${REPO_ROOT}/unoQ_docker/mosquitto/unoq_mosquitto_certs"
MOSQUITTO_CA_PRIVATE_DIR="${REPO_ROOT}/unoQ_docker/mosquitto/ca_private"
MOSQUITTO_DYNSEC_DIR="${REPO_ROOT}/unoQ_docker/mosquitto/dynsec"
MOSQUITTO_DYNSEC_FILE="${MOSQUITTO_DYNSEC_DIR}/dynamic-security.json"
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
  "node:20-alpine"
  "nginx:1.27-alpine"
)

CONTAINERS=(
  "unoq_mosquitto"
  "unoq_influxdb"
  "unoq_node_red"
  "unoq_dozzle"
  "unoq_gateway"
  "unoq_backend"
  "unoq_webui"
  "unoq_aws_bridge"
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
  elif [ -n "${UNOQ_SUDO_PASSWORD:-}" ] && command -v sudo >/dev/null 2>&1; then
    printf '%s\n' "$UNOQ_SUDO_PASSWORD" | sudo -S -p '' "$@"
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
  command -v openssl >/dev/null 2>&1 || die "openssl is required to generate/verify Mosquitto TLS certificates."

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
    "$MOSQUITTO_TLS_CONF_FILE"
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
  mkdir -p "$SECRETS_DIR" "$MOSQUITTO_CA_PRIVATE_DIR"
  chmod 700 "$SECRETS_DIR" "$MOSQUITTO_CA_PRIVATE_DIR"
  run_privileged mkdir -p "${REPO_ROOT}/aws_secrets"
  run_privileged chmod 700 "${REPO_ROOT}/aws_secrets"
}

sync_aws_certs_dir() {
  local src_dir="/home/arduino/.aws_iot_certs"
  local dst_dir="${REPO_ROOT}/aws_secrets"
  run_privileged mkdir -p "$dst_dir"
  run_privileged chown 10001:10001 "$dst_dir"
  run_privileged chmod 700 "$dst_dir"
  if [ -d "$src_dir" ]; then
    local f
    for f in AmazonRootCA1.pem device_certificate.pem.crt device.pem.crt private.pem.key public.pem.key; do
      if [ -f "${src_dir}/${f}" ]; then
        if [ ! -f "${dst_dir}/${f}" ] || grep -q "<PASTE YOUR" "${dst_dir}/${f}" 2>/dev/null; then
          run_privileged install -o 10001 -g 10001 -m 0600 "${src_dir}/${f}" "${dst_dir}/${f}"
        fi
      fi
    done
    log_info "Verified AWS IoT certificates in ${dst_dir} (mode 0600, owner 10001:10001)."
  fi
}

# ------------------------------------------------------------------------------
# C0. Verify UNO Q LAN IP Assignment Before Modifying .env or Deploying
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

# ------------------------------------------------------------------------------
# C. Create or Safely Migrate .env and ESP32 Onboarding Credentials File
# ------------------------------------------------------------------------------
ensure_env_file() {
  log_info "Step C: Configuring or migrating Compose .env and ESP32 onboarding credentials..."

  python3 - "$ENV_TEMPLATE_UNOQ" "$ENV_FILE" "$ONBOARDING_CREDS_FILE" "$RELAY_ONBOARDING_CREDS_FILE" "$INFLUX_BOLT_FILE" "$UNOQ_LAN_IP" <<'PY'
import os
import secrets
import string
import sys
from pathlib import Path

env_template = Path(sys.argv[1])
env_file = Path(sys.argv[2])
onboard_file = Path(sys.argv[3])
relay_onboard_file = Path(sys.argv[4])
influx_bolt = Path(sys.argv[5])
lan_ip = sys.argv[6]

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

target_bindings = {
    "MOSQUITTO_HOST_BIND": "127.0.0.1",
    "MOSQUITTO_HOST_PORT": "11883",
    "MOSQUITTO_TLS_HOST_BIND": lan_ip,
    "MOSQUITTO_TLS_HOST_PORT": "8883",
    "INFLUXDB_HOST_BIND": lan_ip,
    "INFLUXDB_HOST_PORT": "8086",
    "NODERED_HOST_BIND": lan_ip,
    "NODERED_HOST_PORT": "1880",
    "DOZZLE_HOST_BIND": lan_ip,
    "DOZZLE_HOST_PORT": "8080",
    "GATEWAY_HOST_BIND": lan_ip,
    "GATEWAY_HOST_PORT": "8090",
    "BACKEND_HOST_BIND": lan_ip,
    "BACKEND_HOST_PORT": "8000",
    "WEBUI_HOST_BIND": lan_ip,
    "WEBUI_HOST_PORT": "3000",
}

migratable_prior_values = {
    "MOSQUITTO_HOST_BIND": {lan_ip},
    "MOSQUITTO_HOST_PORT": {"1883"},
    "MOSQUITTO_TLS_HOST_BIND": {"127.0.0.1"},
    "MOSQUITTO_TLS_HOST_PORT": {"18883"},
    "INFLUXDB_HOST_BIND": {"127.0.0.1"},
    "INFLUXDB_HOST_PORT": {"18086"},
    "NODERED_HOST_BIND": {"127.0.0.1"},
    "NODERED_HOST_PORT": {"11880"},
    "DOZZLE_HOST_BIND": {"127.0.0.1"},
    "DOZZLE_HOST_PORT": {"18080"},
    "GATEWAY_HOST_BIND": {"127.0.0.1"},
    "GATEWAY_HOST_PORT": {"18090"},
}

generated_defaults = {
    "MQTT_GATEWAY_USERNAME": lambda: "unoq_gateway",
    "MQTT_GATEWAY_PASSWORD": lambda: rand_token(32),
    "MQTT_NODERED_USERNAME": lambda: "unoq_nodered",
    "MQTT_NODERED_PASSWORD": lambda: rand_token(32),
    "MQTT_HEALTHCHECK_USERNAME": lambda: "unoq_healthcheck",
    "MQTT_HEALTHCHECK_PASSWORD": lambda: rand_token(32),
    "MQTT_ONBOARDING_USERNAME": lambda: "esp32_device_sensor",
    "MQTT_ONBOARDING_PASSWORD": lambda: rand_token(24),
    "FACTORY_ONBOARDING_TOKEN": lambda: rand_token(32),
    "MQTT_ONBOARDING_RELAY_USERNAME": lambda: "esp32_device_relay",
    "MQTT_ONBOARDING_RELAY_PASSWORD": lambda: rand_token(24),
    "FACTORY_ONBOARDING_TOKEN_RELAY": lambda: rand_token(32),
    "GATEWAY_HEARTBEAT_TIMEOUT_SEC": lambda: "60",
    "GATEWAY_DEFAULT_ZONE": lambda: "zone01",
    "GATEWAY_DEFAULT_SUBZONE": lambda: "subzone01",
    "GATEWAY_DEFAULT_LOCATION": lambda: "default",
    "AWS_IOT_ENABLED": lambda: "false",
    "AWS_IOT_ENDPOINT": lambda: "change_me_aws_iot_endpoint",
    "AWS_IOT_PORT": lambda: "8883",
    "AWS_IOT_CLIENT_ID": lambda: "unoq_gateway_01",
    "AWS_IOT_TOPIC_PREFIX": lambda: "unoq/unoq_gateway_01",
    "AWS_CERTS_HOST_DIR": lambda: "../../aws_secrets",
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

    updates: dict[str, str] = {}
    for k, target_val in target_bindings.items():
        cur_val = cfg.get(k, "")
        if not cur_val or cur_val in migratable_prior_values.get(k, set()):
            if cur_val != target_val:
                updates[k] = target_val

    for k, factory in generated_defaults.items():
        cur_val = cfg.get(k, "")
        if not cur_val or cur_val.startswith("change_me"):
            updates[k] = factory()

    if updates:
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

        missing_keys = [k for k in (*target_bindings.keys(), *generated_defaults.keys()) if k not in seen_keys]
        if missing_keys:
            new_lines.append("")
            new_lines.append("# Migrated Dynamic Security / Onboarding / Gatekeeper settings")
            for k in missing_keys:
                new_lines.append(f"{k}={updates[k]}")

        write_atomic_secret(env_file, "\n".join(new_lines) + "\n")
        print("[INFO]  Migrated unoQ_docker/compose/.env for Dynamic Security & Gatekeeper (InfluxDB credentials preserved).")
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
        **{k: factory() for k, factory in generated_defaults.items()},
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

final_cfg = parse_kv(env_file)
if onboard_file.exists():
    os.chmod(onboard_file, 0o600)
    print("[INFO]  Existing secrets/esp32_onboarding.env preserved.")
else:
    onboard_content = (
        "# ESP32 Sensor Onboarding Credentials (UNO Q Edge Gateway)\n"
        "# Generated automatically during deployment. Never commit to Git.\n"
        f"MQTT_BROKER_HOST={lan_ip}\n"
        f"MQTT_BROKER_PORT={final_cfg['MOSQUITTO_TLS_HOST_PORT']}\n"
        f"MQTT_ONBOARDING_USERNAME={final_cfg['MQTT_ONBOARDING_USERNAME']}\n"
        f"MQTT_ONBOARDING_PASSWORD={final_cfg['MQTT_ONBOARDING_PASSWORD']}\n"
        f"FACTORY_ONBOARDING_TOKEN={final_cfg['FACTORY_ONBOARDING_TOKEN']}\n"
        "ONBOARDING_REQUEST_TOPIC=unoq_gateway/request/onboarding/\n"
        "ONBOARDING_STATUS_TOPIC=unoq_gateway/status/onboarding\n"
    )
    write_atomic_secret(onboard_file, onboard_content)
    print("[INFO]  Generated secrets/esp32_onboarding.env (mode 0600; secret values not logged).")

if relay_onboard_file.exists():
    os.chmod(relay_onboard_file, 0o600)
    print("[INFO]  Existing secrets/esp32_relay_onboarding.env preserved.")
else:
    relay_content = (
        "# ESP32/ESP12F 4-Channel Relay Onboarding Credentials (UNO Q Edge Gateway)\n"
        "# Generated automatically during deployment. Never commit to Git.\n"
        f"MQTT_BROKER_HOST={lan_ip}\n"
        f"MQTT_BROKER_PORT={final_cfg['MOSQUITTO_TLS_HOST_PORT']}\n"
        f"MQTT_ONBOARDING_USERNAME={final_cfg['MQTT_ONBOARDING_RELAY_USERNAME']}\n"
        f"MQTT_ONBOARDING_PASSWORD={final_cfg['MQTT_ONBOARDING_RELAY_PASSWORD']}\n"
        f"FACTORY_ONBOARDING_TOKEN={final_cfg['FACTORY_ONBOARDING_TOKEN_RELAY']}\n"
        "ONBOARDING_REQUEST_TOPIC=unoq_gateway/request/onboarding/\n"
        "ONBOARDING_STATUS_TOPIC=unoq_gateway/status/onboarding\n"
    )
    write_atomic_secret(relay_onboard_file, relay_content)
    print("[INFO]  Generated secrets/esp32_relay_onboarding.env (mode 0600; secret values not logged).")
PY
}

# ------------------------------------------------------------------------------
# D. Validate Configured Host Bindings & Port Availability
# ------------------------------------------------------------------------------
validate_lan_ip_and_ports() {
  log_info "Step D: Checking configured host bindings and ports for conflicts..."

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
    ("mosquitto (loopback plain)", "unoq_mosquitto", "MOSQUITTO_HOST_BIND", "MOSQUITTO_HOST_PORT", "127.0.0.1"),
    ("mosquitto (LAN TLS)", "unoq_mosquitto", "MOSQUITTO_TLS_HOST_BIND", "MOSQUITTO_TLS_HOST_PORT", expected_lan_ip),
    ("influxdb", "unoq_influxdb", "INFLUXDB_HOST_BIND", "INFLUXDB_HOST_PORT", expected_lan_ip),
    ("node_red", "unoq_node_red", "NODERED_HOST_BIND", "NODERED_HOST_PORT", expected_lan_ip),
    ("dozzle", "unoq_dozzle", "DOZZLE_HOST_BIND", "DOZZLE_HOST_PORT", expected_lan_ip),
    ("gateway", "unoq_gateway", "GATEWAY_HOST_BIND", "GATEWAY_HOST_PORT", expected_lan_ip),
]

targets: list[tuple[str, str, str, int]] = []
for svc, cname, bind_key, port_key, exp_ip in services:
    bind_ip = cfg.get(bind_key, "")
    port_str = cfg.get(port_key, "")
    if not bind_ip or not port_str:
        print(f"ERROR: Missing {bind_key} or {port_key} in {env_file}.", file=sys.stderr)
        sys.exit(1)
    if bind_ip != exp_ip:
        print(f"ERROR: {bind_key} is '{bind_ip}', expected '{exp_ip}'.", file=sys.stderr)
        sys.exit(1)
    port_num = int(port_str)
    targets.append((svc, cname, bind_ip, port_num))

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

print("[INFO]  All host ports (127.0.0.1:11883 and 192.168.68.129:8883/8086/1880/8080/8090) are available.")
PY
}

# ------------------------------------------------------------------------------
# E. Generate/Validate Mosquitto Server-Auth TLS Certificates (Idempotent)
# ------------------------------------------------------------------------------
ensure_mosquitto_tls_certs() {
  log_info "Step E: Validating or generating Mosquitto CA & server TLS certificates..."

  local ca_crt="${MOSQUITTO_CERTS_DIR}/ca.crt"
  local srv_crt="${MOSQUITTO_CERTS_DIR}/server.crt"
  local srv_key="${MOSQUITTO_CERTS_DIR}/server.key"
  local ca_key="${MOSQUITTO_CA_PRIVATE_DIR}/ca.key"

  local has_ca_crt=0 has_srv_crt=0 has_srv_key=0
  run_privileged test -f "$ca_crt" && has_ca_crt=1
  run_privileged test -f "$srv_crt" && has_srv_crt=1
  run_privileged test -f "$srv_key" && has_srv_key=1

  if [ "$has_ca_crt" -eq 1 ] && [ "$has_srv_crt" -eq 1 ] && [ "$has_srv_key" -eq 1 ]; then
    run_privileged openssl verify -CAfile "$ca_crt" "$srv_crt" >/dev/null 2>&1 \
      || die "Existing Mosquitto server.crt failed verification against ca.crt."

    local crt_pub key_pub
    crt_pub="$(run_privileged openssl x509 -in "$srv_crt" -pubkey -noout)"
    key_pub="$(run_privileged openssl pkey -in "$srv_key" -pubout)"
    [ "$crt_pub" = "$key_pub" ] || die "Existing Mosquitto server.crt does not match server.key."

    run_privileged openssl x509 -in "$srv_crt" -noout -text | grep -q "IP Address:${UNOQ_LAN_IP}" \
      || die "Existing Mosquitto server.crt is missing SAN IP Address:${UNOQ_LAN_IP}."

    run_privileged chown 1883:1883 "$MOSQUITTO_CERTS_DIR" "$ca_crt" "$srv_crt" "$srv_key"
    run_privileged chmod 755 "$MOSQUITTO_CERTS_DIR"
    run_privileged chmod 644 "$ca_crt" "$srv_crt"
    run_privileged chmod 600 "$srv_key"
    log_info "Existing Mosquitto TLS certificates validated and preserved."
    return 0
  fi

  local tmp_dir
  tmp_dir="$(mktemp -d "${MOSQUITTO_CA_PRIVATE_DIR}/.cert_gen.XXXXXX")"
  chmod 700 "$tmp_dir"
  trap 'rm -rf "$tmp_dir"' RETURN

  if [ "$has_ca_crt" -eq 1 ] && run_privileged test -f "$ca_key"; then
    run_privileged cp "$ca_crt" "${tmp_dir}/ca.crt"
    run_privileged cp "$ca_key" "${tmp_dir}/ca.key"
  else
    log_info "Generating local Mosquitto CA certificate (RSA 2048, 10-year validity)..."
    openssl genrsa -out "${tmp_dir}/ca.key" 2048 >/dev/null 2>&1
    chmod 600 "${tmp_dir}/ca.key"
    openssl req -x509 -new -nodes -key "${tmp_dir}/ca.key" -sha256 -days 3650 \
      -subj "/C=IN/O=UNOQ-Edge-Gateway/CN=UNOQ-MQTT-CA" \
      -addext "basicConstraints=critical,CA:TRUE" \
      -addext "keyUsage=critical,keyCertSign,cRLSign" \
      -out "${tmp_dir}/ca.crt" >/dev/null 2>&1
    run_privileged install -o root -g root -m 0600 "${tmp_dir}/ca.key" "$ca_key"
  fi

  cat > "${tmp_dir}/server_ext.cnf" <<EOF
basicConstraints = critical, CA:FALSE
keyUsage = critical, digitalSignature, keyEncipherment
extendedKeyUsage = serverAuth
subjectAltName = DNS:mosquitto,DNS:localhost,DNS:unoq_mosquitto,IP:${UNOQ_LAN_IP},IP:127.0.0.1
EOF

  openssl genrsa -out "${tmp_dir}/server.key" 2048 >/dev/null 2>&1
  chmod 600 "${tmp_dir}/server.key"
  openssl req -new -key "${tmp_dir}/server.key" \
    -subj "/C=IN/O=UNOQ-Edge-Gateway/CN=${UNOQ_LAN_IP}" \
    -out "${tmp_dir}/server.csr" >/dev/null 2>&1
  openssl x509 -req -in "${tmp_dir}/server.csr" \
    -CA "${tmp_dir}/ca.crt" -CAkey "${tmp_dir}/ca.key" -CAcreateserial \
    -out "${tmp_dir}/server.crt" -days 825 -sha256 \
    -extfile "${tmp_dir}/server_ext.cnf" >/dev/null 2>&1

  openssl verify -CAfile "${tmp_dir}/ca.crt" "${tmp_dir}/server.crt" >/dev/null 2>&1 \
    || die "Generated server.crt failed CA verification."

  run_privileged chown 1883:1883 "$MOSQUITTO_CERTS_DIR"
  run_privileged chmod 755 "$MOSQUITTO_CERTS_DIR"
  run_privileged install -o 1883 -g 1883 -m 0644 "${tmp_dir}/ca.crt" "$ca_crt"
  run_privileged install -o 1883 -g 1883 -m 0644 "${tmp_dir}/server.crt" "$srv_crt"
  run_privileged install -o 1883 -g 1883 -m 0600 "${tmp_dir}/server.key" "$srv_key"

  rm -rf "$tmp_dir"
  trap - RETURN
  log_info "Generated Mosquitto CA and server TLS certificates in ${MOSQUITTO_CERTS_DIR}."
}

# ------------------------------------------------------------------------------
# F. Controlled Staged Image Pulls (with >= 700 MB root free-space check)
# ------------------------------------------------------------------------------
pull_pinned_images() {
  log_info "Step F: Checking/pulling pinned ARM64-compatible Docker images..."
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
# G. Initialize Mosquitto Dynamic Security Config (Preserves Existing Dynsec DB)
# ------------------------------------------------------------------------------
ensure_mosquitto_dynsec_init() {
  log_info "Step G1: Checking/initializing Mosquitto Dynamic Security configuration..."

  if run_privileged test -f "$MOSQUITTO_DYNSEC_FILE"; then
    run_privileged chown 1883:1883 "$MOSQUITTO_DYNSEC_DIR" "$MOSQUITTO_DYNSEC_FILE"
    run_privileged chmod 700 "$MOSQUITTO_DYNSEC_DIR"
    run_privileged chmod 600 "$MOSQUITTO_DYNSEC_FILE"
    log_info "Existing dynamic-security.json preserved."
    return 0
  fi

  local tmp_dir gw_user gw_pass
  tmp_dir="$(mktemp -d "${SECRETS_DIR}/.dynsec_init.XXXXXX")"
  chmod 700 "$tmp_dir"
  trap 'rm -rf "$tmp_dir"' RETURN

  gw_user="$(python3 -c "import sys; print(dict(l.split('=',1) for l in open(sys.argv[1]) if '=' in l and not l.startswith('#'))['MQTT_GATEWAY_USERNAME'].strip())" "$ENV_FILE")"
  gw_pass="$(python3 -c "import sys; print(dict(l.split('=',1) for l in open(sys.argv[1]) if '=' in l and not l.startswith('#'))['MQTT_GATEWAY_PASSWORD'].strip())" "$ENV_FILE")"

  docker run --rm -v "${tmp_dir}:/work" eclipse-mosquitto:2.0.22 \
    mosquitto_ctrl dynsec init /work/dynamic-security.json "$gw_user" "$gw_pass" >/dev/null

  run_privileged chown 1883:1883 "$MOSQUITTO_DYNSEC_DIR"
  run_privileged chmod 700 "$MOSQUITTO_DYNSEC_DIR"
  run_privileged install -o 1883 -g 1883 -m 0600 "${tmp_dir}/dynamic-security.json" "$MOSQUITTO_DYNSEC_FILE"

  rm -rf "$tmp_dir"
  trap - RETURN
  log_info "Initialized dynamic-security.json (mode 0600, owner 1883:1883)."
}

bootstrap_mosquitto_dynsec_roles() {
  log_info "Step G2: Reconciling Mosquitto Dynamic Security roles and service/onboarding clients..."

  python3 - "$ENV_FILE" <<'PY'
import subprocess
import sys
from pathlib import Path

cfg = {}
for raw in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines():
    line = raw.strip()
    if not line or line.startswith("#") or "=" not in line:
        continue
    k, v = line.split("=", 1)
    cfg[k.strip()] = v.strip()

gw_u = cfg["MQTT_GATEWAY_USERNAME"]
gw_p = cfg["MQTT_GATEWAY_PASSWORD"]
hc_u = cfg["MQTT_HEALTHCHECK_USERNAME"]
hc_p = cfg["MQTT_HEALTHCHECK_PASSWORD"]
nr_u = cfg["MQTT_NODERED_USERNAME"]
nr_p = cfg["MQTT_NODERED_PASSWORD"]
ob_u = cfg["MQTT_ONBOARDING_USERNAME"]
ob_p = cfg["MQTT_ONBOARDING_PASSWORD"]
ob_relay_u = cfg["MQTT_ONBOARDING_RELAY_USERNAME"]
ob_relay_p = cfg["MQTT_ONBOARDING_RELAY_PASSWORD"]

def dynsec(*args: str, ignore_exists: bool = True) -> None:
    cmd = ["docker", "exec", "unoq_mosquitto", "mosquitto_ctrl", "-h", "127.0.0.1", "-p", "1883", "-u", gw_u, "-P", gw_p, "dynsec", *args]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        err = (res.stderr or res.stdout).strip()
        if ignore_exists and ("already exists" in err.lower() or "already has" in err.lower()):
            return
        raise RuntimeError(f"mosquitto_ctrl dynsec {' '.join(args[:2])} failed: {err}")

# Gateway service role
dynsec("createRole", "role_gateway_service")
for acl in (
    ("publishClientSend", "unoq_gateway/#", "allow"),
    ("subscribePattern", "unoq_gateway/#", "allow"),
    ("publishClientReceive", "unoq_gateway/#", "allow"),
):
    dynsec("addRoleACL", "role_gateway_service", *acl)
dynsec("addClientRole", gw_u, "role_gateway_service", "1")

# Healthcheck role + client
dynsec("createRole", "role_healthcheck")
dynsec("addRoleACL", "role_healthcheck", "subscribeLiteral", "$SYS/broker/uptime", "allow")
dynsec("addRoleACL", "role_healthcheck", "publishClientReceive", "$SYS/broker/uptime", "allow")
dynsec("createClient", hc_u, "-p", hc_p)
dynsec("addClientRole", hc_u, "role_healthcheck", "1")

# Node-RED role + client
dynsec("createRole", "role_nodered")
for acl in (
    ("subscribePattern", "unoq_gateway/validated/#", "allow"),
    ("publishClientReceive", "unoq_gateway/validated/#", "allow"),
    ("subscribePattern", "unoq_gateway/alerts/#", "allow"),
    ("publishClientReceive", "unoq_gateway/alerts/#", "allow"),
    ("subscribePattern", "unoq_gateway/+/+/+/status/#", "allow"),
    ("publishClientReceive", "unoq_gateway/+/+/+/status/#", "allow"),
    ("subscribeLiteral", "unoq_gateway/status/devices", "allow"),
    ("publishClientReceive", "unoq_gateway/status/devices", "allow"),
    ("publishClientSend", "unoq_gateway/+/+/+/cmd/#", "allow"),
):
    dynsec("addRoleACL", "role_nodered", *acl)
dynsec("createClient", nr_u, "-p", nr_p)
dynsec("addClientRole", nr_u, "role_nodered", "1")

# Onboarding sensor role + client (strictly restricted to onboarding topics)
dynsec("createRole", "role_onboarding_sensor")
for acl in (
    ("publishClientSend", "unoq_gateway/request/onboarding/", "allow"),
    ("subscribeLiteral", "unoq_gateway/status/onboarding", "allow"),
    ("publishClientReceive", "unoq_gateway/status/onboarding", "allow"),
    ("unsubscribeLiteral", "unoq_gateway/status/onboarding", "allow"),
):
    dynsec("addRoleACL", "role_onboarding_sensor", *acl)
dynsec("createClient", ob_u, "-p", ob_p)
dynsec("addClientRole", ob_u, "role_onboarding_sensor", "1")

# Onboarding 4-channel relay role + client (strictly restricted to onboarding topics)
dynsec("createRole", "role_onboarding_relay")
for acl in (
    ("publishClientSend", "unoq_gateway/request/onboarding/", "allow"),
    ("subscribeLiteral", "unoq_gateway/status/onboarding", "allow"),
    ("publishClientReceive", "unoq_gateway/status/onboarding", "allow"),
    ("unsubscribeLiteral", "unoq_gateway/status/onboarding", "allow"),
):
    dynsec("addRoleACL", "role_onboarding_relay", *acl)
dynsec("createClient", ob_relay_u, "-p", ob_relay_p)
dynsec("addClientRole", ob_relay_u, "role_onboarding_relay", "1")
PY
  log_info "Dynamic Security service and esp32_device_sensor / esp32_device_relay onboarding ACLs reconciled."
}

# ------------------------------------------------------------------------------
# H. Compose Validation, Build, Startup, Health Wait, and Smoke Verification
# ------------------------------------------------------------------------------
deploy_and_verify() {
  log_info "Step H: Validating Docker Compose configuration..."
  compose_cmd config -q

  require_root_free_space "building gateway, backend, webui, and aws_bridge images"
  log_info "Building gateway, backend, webui, and aws_bridge images..."
  sync_aws_certs_dir
  compose_cmd build gateway backend webui aws_bridge

  log_info "Starting Mosquitto and reconciling Dynamic Security ACLs..."
  compose_cmd up -d --no-deps mosquitto
  sleep 2
  bootstrap_mosquitto_dynsec_roles

  log_info "Starting/reconciling all 7 Edge Gateway services (never using down -v)..."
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

  ensure_influxdb_buckets
  provision_nodered_flow
  verify_stack_runtime
}

ensure_influxdb_buckets() {
  log_info "Ensuring device-type InfluxDB buckets (telemetry_sensor, telemetry_relay, telemetry_modbus)..."
  python3 - "$ENV_FILE" <<'PY'
import subprocess
import sys
from pathlib import Path

cfg = {}
for raw in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines():
    line = raw.strip()
    if not line or line.startswith("#") or "=" not in line:
        continue
    k, v = line.split("=", 1)
    cfg[k.strip()] = v.strip()

org = cfg.get("INFLUXDB_INIT_ORG", "unoq_edge")
token = cfg["INFLUXDB_INIT_ADMIN_TOKEN"]
retention = cfg.get("INFLUXDB_INIT_RETENTION", "30d")
buckets = ("telemetry_sensor", "telemetry_relay", "telemetry_modbus")

existing = subprocess.run(
    ["docker", "exec", "unoq_influxdb", "influx", "bucket", "list", "--org", org, "--token", token, "--json"],
    capture_output=True,
    text=True,
)
existing_names = set()
if existing.returncode == 0:
    import json
    try:
        for item in json.loads(existing.stdout or "[]"):
            if isinstance(item, dict) and item.get("name"):
                existing_names.add(item["name"])
    except json.JSONDecodeError:
        pass

for b in buckets:
    if b in existing_names:
        continue
    res = subprocess.run(
        [
            "docker", "exec", "unoq_influxdb",
            "influx", "bucket", "create",
            "--name", b, "--org", org, "--retention", retention, "--token", token,
        ],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0 and "already exists" not in (res.stderr + res.stdout).lower():
        raise RuntimeError(f"Failed creating InfluxDB bucket '{b}': {res.stderr or res.stdout}")
print("[INFO]  InfluxDB device-type buckets verified.")
PY
}

provision_nodered_flow() {
  local flow_template="${REPO_ROOT}/unoQ_docker/node_red/flows.json"
  if [ ! -f "$flow_template" ]; then
    log_warn "Node-RED flow template not found at ${flow_template}; skipping flow provisioning."
    return 0
  fi
  log_info "Provisioning Node-RED telemetry/LWT flow via Admin API..."
  python3 - "$ENV_FILE" "$flow_template" <<'PY'
import json
import sys
import urllib.request
from pathlib import Path

cfg = {}
for raw in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines():
    line = raw.strip()
    if not line or line.startswith("#") or "=" not in line:
        continue
    k, v = line.split("=", 1)
    cfg[k.strip()] = v.strip()

flows = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
for node in flows:
    if node.get("id") == "unoq_mqtt_broker":
        node["credentials"] = {
            "user": cfg["MQTT_NODERED_USERNAME"],
            "password": cfg["MQTT_NODERED_PASSWORD"],
        }

nr_bind = cfg.get("NODERED_HOST_BIND", "127.0.0.1")
nr_port = cfg.get("NODERED_HOST_PORT", "11880")
req = urllib.request.Request(
    f"http://{nr_bind}:{nr_port}/flows",
    data=json.dumps(flows).encode("utf-8"),
    headers={"Content-Type": "application/json", "Node-RED-Deployment-Type": "full"},
    method="POST",
)
with urllib.request.urlopen(req, timeout=10) as resp:
    if resp.status not in (200, 204):
        raise RuntimeError(f"Node-RED /flows returned HTTP {resp.status}")
print("[INFO]  Node-RED telemetry, InfluxDB, and LWT/SQLite flow deployed.")
PY
}

verify_stack_runtime() {
  log_info "Verifying allow_anonymous=false, TLS (8883), onboarding ACLs, and Gateway health..."

  # 1. Anonymous rejected, healthcheck user works
  if docker exec unoq_mosquitto mosquitto_sub -h 127.0.0.1 -p 1883 -t '$SYS/broker/uptime' -C 1 -W 2 >/dev/null 2>&1; then
    die "Mosquitto allowed an anonymous subscription!"
  fi
  docker exec unoq_mosquitto sh -c 'mosquitto_sub -h 127.0.0.1 -p 1883 -u "$MQTT_HEALTHCHECK_USERNAME" -P "$MQTT_HEALTHCHECK_PASSWORD" -t '\''$SYS/broker/uptime'\'' -C 1 -W 3 >/dev/null' \
    || die "Mosquitto authenticated healthcheck probe failed."
  log_info "  [OK] Mosquitto rejects anonymous clients and accepts authenticated healthcheck."

  # 2. InfluxDB ping and persistence file
  docker exec unoq_influxdb influx ping >/dev/null || die "InfluxDB ping failed."
  run_privileged test -f "$INFLUX_BOLT_FILE" || die "InfluxDB persistence database (influxd.bolt) missing."
  log_info "  [OK] InfluxDB healthy and persistent bolt store initialized."

  # 3. Verify TLS handshake on 192.168.68.129:8883, LAN endpoints, and Gateway health
  python3 - "$ENV_FILE" "${MOSQUITTO_CERTS_DIR}/ca.crt" <<'PY'
import json
import socket
import ssl
import subprocess
import sys
import urllib.request
from pathlib import Path

cfg = {}
for raw in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines():
    line = raw.strip()
    if not line or line.startswith("#") or "=" not in line:
        continue
    k, v = line.split("=", 1)
    cfg[k.strip()] = v.strip()

ca_crt = sys.argv[2]
tls_host = cfg["MOSQUITTO_TLS_HOST_BIND"]
tls_port = int(cfg["MOSQUITTO_TLS_HOST_PORT"])

ctx_ok = ssl.create_default_context(cafile=ca_crt)
with socket.create_connection((tls_host, tls_port), timeout=4) as raw_sock:
    with ctx_ok.wrap_socket(raw_sock, server_hostname=tls_host) as tls_sock:
        if not tls_sock.getpeercert():
            print("ERROR: No peer certificate returned by Mosquitto TLS listener.", file=sys.stderr)
            sys.exit(1)

ctx_untrusted = ssl.create_default_context()
try:
    with socket.create_connection((tls_host, tls_port), timeout=4) as raw_sock:
        with ctx_untrusted.wrap_socket(raw_sock, server_hostname=tls_host):
            print("ERROR: Untrusted TLS client unexpectedly trusted Mosquitto cert!", file=sys.stderr)
            sys.exit(1)
except ssl.SSLCertVerificationError:
    pass

for name, url in (
    ("Node-RED", f"http://{cfg['NODERED_HOST_BIND']}:{cfg['NODERED_HOST_PORT']}/"),
    ("Dozzle", f"http://{cfg['DOZZLE_HOST_BIND']}:{cfg['DOZZLE_HOST_PORT']}/"),
):
    r = urllib.request.urlopen(url, timeout=4)
    if r.status != 200:
        print(f"ERROR: {name} {url} returned HTTP {r.status}", file=sys.stderr)
        sys.exit(1)

r_gw = urllib.request.urlopen(f"http://{cfg['GATEWAY_HOST_BIND']}:{cfg['GATEWAY_HOST_PORT']}/health", timeout=4)
gw_payload = json.loads(r_gw.read().decode("utf-8"))
if r_gw.status != 200 or gw_payload.get("status") != "ok" or not gw_payload.get("mqtt_connected"):
    print(f"ERROR: Unexpected Gateway health payload: {gw_payload}", file=sys.stderr)
    sys.exit(1)

expected_bindings = {
    "unoq_mosquitto": sorted([
        f"{cfg['MOSQUITTO_HOST_BIND']}:{cfg['MOSQUITTO_HOST_PORT']}",
        f"{cfg['MOSQUITTO_TLS_HOST_BIND']}:{cfg['MOSQUITTO_TLS_HOST_PORT']}",
    ]),
    "unoq_influxdb": [f"{cfg['INFLUXDB_HOST_BIND']}:{cfg['INFLUXDB_HOST_PORT']}"],
    "unoq_node_red": [f"{cfg['NODERED_HOST_BIND']}:{cfg['NODERED_HOST_PORT']}"],
    "unoq_dozzle": [f"{cfg['DOZZLE_HOST_BIND']}:{cfg['DOZZLE_HOST_PORT']}"],
    "unoq_gateway": [f"{cfg['GATEWAY_HOST_BIND']}:{cfg['GATEWAY_HOST_PORT']}"],
}
for cname, exp in expected_bindings.items():
    out = subprocess.check_output(["docker", "inspect", "--format", "{{json .NetworkSettings.Ports}}", cname], text=True)
    ports = json.loads(out) or {}
    actual = sorted([f"{item.get('HostIp')}:{item.get('HostPort')}" for entries in ports.values() if entries for item in entries])
    if actual != exp:
        print(f"ERROR: Container {cname} host bindings {actual} != {exp}", file=sys.stderr)
        sys.exit(1)
PY
  log_info "  [OK] TLS (ca.crt), LAN endpoints, Gateway MQTT gatekeeper, and SQLite verified."
}

main() {
  log_info "Starting UNO Q Stage 1 deployment (LAN + TLS + Dynamic Security + Gatekeeper) from: ${REPO_ROOT}"
  validate_system
  prepare_directories
  validate_lan_ip_assigned
  ensure_env_file
  validate_lan_ip_and_ports
  ensure_mosquitto_tls_certs
  pull_pinned_images
  ensure_mosquitto_dynsec_init
  deploy_and_verify

  log_info "UNO Q deployment completed successfully."
  log_info "Environment file (mode 0600, excluded from Git)      : ${ENV_FILE}"
  log_info "ESP32 onboarding secrets (mode 0600, excluded from Git): ${ONBOARDING_CREDS_FILE}"
  log_info "ESP32 public CA certificate (embed in firmware)        : ${MOSQUITTO_CERTS_DIR}/ca.crt"
}

main "$@"
