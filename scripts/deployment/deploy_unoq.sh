#!/usr/bin/env bash
# UNO Q Industrial Edge Gateway - Idempotent Stage 1 Deployment Script (UNO Q LAN + Mosquitto TLS)
# Target platform: Debian 13 ARM64 (/home/arduino/unoq_edge_gateway)
#
# Deployment posture:
#   - Mosquitto TLS (server-only auth, require_certificate false):
#       192.168.68.129:8883 -> 8883 (LAN-accessible MQTTS for ESP32 devices)
#       127.0.0.1:11883     -> 1883 (loopback-only plaintext for local diagnostics; internal Docker uses mosquitto:1883)
#   - Other LAN-bound services (192.168.68.129):
#       InfluxDB  : 192.168.68.129:8086 -> 8086
#       Node-RED  : 192.168.68.129:1880 -> 1880
#       Dozzle    : 192.168.68.129:8080 -> 8080
#       Gateway   : 192.168.68.129:8090 -> 8090
#   - InfluxDB 2.x uses locally generated admin credentials & token (never overwritten).
#   - Local Mosquitto CA (ca.crt) and server certificate (server.crt/server.key) are
#     generated once on UNO Q inside unoQ_docker/mosquitto/unoq_mosquitto_certs (excluded from Git).
#
# Responsibilities:
#   A. System, Docker, Python, OpenSSL, filesystem, and repository validation
#   B. Persistent bind-mount directory preparation via prepare_docker_dirs.py
#   C. Idempotent UNO Q .env creation or safe migration (preserves InfluxDB creds)
#   D. LAN IP assignment validation & host port conflict checks
#   E. Local CA & Mosquitto server TLS certificate generation/validation
#   F. Staged pinned image pulls & gateway build with >= 700 MB root free-space guard
#   G. Compose validation, startup, health wait, and TLS + LAN smoke verification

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
MOSQUITTO_TLS_CONF_FILE="${REPO_ROOT}/unoQ_docker/mosquitto/config/tls01.conf"
MOSQUITTO_CERTS_DIR="${REPO_ROOT}/unoQ_docker/mosquitto/unoq_mosquitto_certs"
MOSQUITTO_CA_PRIVATE_DIR="${REPO_ROOT}/unoQ_docker/mosquitto/ca_private"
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
  mkdir -p "$MOSQUITTO_CA_PRIVATE_DIR"
  chmod 700 "$MOSQUITTO_CA_PRIVATE_DIR"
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
# C. Create or Safely Migrate .env to UNO Q LAN + TLS Profile (Preserves InfluxDB Creds)
# ------------------------------------------------------------------------------
ensure_env_file() {
  log_info "Step C: Configuring or migrating Compose .env for UNO Q LAN + Mosquitto TLS (${UNOQ_LAN_IP})..."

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
    for k, target_val in target_bindings.items():
        cur_val = cfg.get(k, "")
        if not cur_val or cur_val in migratable_prior_values.get(k, set()):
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

        missing_new_keys = [k for k in target_bindings if k not in seen_keys]
        if missing_new_keys:
            new_lines.append("")
            new_lines.append("# UNO Q LAN / TLS Bindings (migrated)")
            for k in missing_new_keys:
                new_lines.append(f"{k}={target_bindings[k]}")

        write_atomic_secret(env_file, "\n".join(new_lines) + "\n")
        print("[INFO]  Migrated unoQ_docker/compose/.env bindings to UNO Q LAN + Mosquitto TLS profile (InfluxDB credentials preserved).")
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
    if bind_ip == "0.0.0.0":
        print(f"ERROR: {bind_key} must not be 0.0.0.0; expected {exp_ip}.", file=sys.stderr)
        sys.exit(1)
    if bind_ip != exp_ip:
        print(f"ERROR: {bind_key} is '{bind_ip}', expected '{exp_ip}'.", file=sys.stderr)
        sys.exit(1)
    try:
        port_num = int(port_str)
        if not (1 <= port_num <= 65535):
            raise ValueError()
    except ValueError:
        print(f"ERROR: Invalid port '{port_str}' for {port_key}.", file=sys.stderr)
        sys.exit(1)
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

  if [ "$has_ca_crt" -eq 1 ] || [ "$has_srv_crt" -eq 1 ] || [ "$has_srv_key" -eq 1 ]; then
    if [ "$has_ca_crt" -eq 1 ] && ! run_privileged test -f "$ca_key"; then
      die "Incomplete Mosquitto certificate set in ${MOSQUITTO_CERTS_DIR} and ca.key is missing. Clean partial certs or restore missing files."
    fi
  fi

  local tmp_dir
  tmp_dir="$(mktemp -d "${MOSQUITTO_CA_PRIVATE_DIR}/.cert_gen.XXXXXX")"
  chmod 700 "$tmp_dir"
  trap 'rm -rf "$tmp_dir"' RETURN

  if [ "$has_ca_crt" -eq 1 ] && run_privileged test -f "$ca_key"; then
    log_info "Reusing existing Mosquitto CA to issue server certificate..."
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

  log_info "Generating Mosquitto server certificate signed by local CA (SAN: ${UNOQ_LAN_IP}, 127.0.0.1, mosquitto, localhost)..."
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
# G. Compose Validation, Build, Startup, Health Wait, and TLS Smoke Verification
# ------------------------------------------------------------------------------
deploy_and_verify() {
  log_info "Step G: Validating Docker Compose configuration..."
  compose_cmd config -q

  require_root_free_space "building gateway image"
  log_info "Building gateway image..."
  compose_cmd build gateway

  log_info "Starting/reconciling Stage 1 services (never using down -v)..."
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
  log_info "Verifying Mosquitto TLS (port 8883), LAN bindings, persistence, and connectivity..."

  # 1. Mosquitto plaintext loopback health + TLS pub/sub inside container using ca.crt (server auth only)
  docker exec unoq_mosquitto mosquitto_sub -h 127.0.0.1 -p 1883 -t '$SYS/broker/uptime' -C 1 -W 3 >/dev/null \
    || die "Mosquitto internal loopback check failed."

  docker exec unoq_mosquitto sh -c '
    mosquitto_pub -h 127.0.0.1 -p 8883 --cafile /mosquitto/unoq_mosquitto_certs/ca.crt -t "gateway01/tls_smoke/test" -m "{\"tls\":\"ok\"}" -r &&
    out="$(mosquitto_sub -h 127.0.0.1 -p 8883 --cafile /mosquitto/unoq_mosquitto_certs/ca.crt -t "gateway01/tls_smoke/test" -C 1 -W 3)" &&
    echo "$out" | grep -q "ok" &&
    mosquitto_pub -h 127.0.0.1 -p 8883 --cafile /mosquitto/unoq_mosquitto_certs/ca.crt -t "gateway01/tls_smoke/test" -n -r
  ' >/dev/null || die "Mosquitto TLS pub/sub smoke test failed."
  log_info "  [OK] Mosquitto TLS pub/sub verified with ca.crt (server-only auth)."

  # 2. InfluxDB ping and persistence file
  docker exec unoq_influxdb influx ping >/dev/null || die "InfluxDB ping failed."
  run_privileged test -f "$INFLUX_BOLT_FILE" || die "InfluxDB persistence database (influxd.bolt) missing."
  log_info "  [OK] InfluxDB healthy and persistent bolt store initialized."

  # 3. Verify LAN TLS handshake on 192.168.68.129:8883, HTTP endpoints, and exact Docker port bindings
  python3 - "$ENV_FILE" "${MOSQUITTO_CERTS_DIR}/ca.crt" <<'PY'
import json
import socket
import ssl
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

ca_crt = sys.argv[2]
tls_host = cfg["MOSQUITTO_TLS_HOST_BIND"]
tls_port = int(cfg["MOSQUITTO_TLS_HOST_PORT"])

# Verify TLS handshake with ca.crt succeeds and validates SAN IP 192.168.68.129
ctx_ok = ssl.create_default_context(cafile=ca_crt)
with socket.create_connection((tls_host, tls_port), timeout=4) as raw_sock:
    with ctx_ok.wrap_socket(raw_sock, server_hostname=tls_host) as tls_sock:
        cert = tls_sock.getpeercert()
        if not cert:
            print("ERROR: No peer certificate returned by Mosquitto TLS listener.", file=sys.stderr)
            sys.exit(1)

# Verify untrusted connection (without our CA) is rejected
ctx_untrusted = ssl.create_default_context()
try:
    with socket.create_connection((tls_host, tls_port), timeout=4) as raw_sock:
        with ctx_untrusted.wrap_socket(raw_sock, server_hostname=tls_host):
            print("ERROR: Untrusted TLS client unexpectedly trusted Mosquitto cert!", file=sys.stderr)
            sys.exit(1)
except ssl.SSLCertVerificationError:
    pass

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

with socket.create_connection((cfg["INFLUXDB_HOST_BIND"], int(cfg["INFLUXDB_HOST_PORT"])), timeout=3):
    pass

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
  log_info "  [OK] TLS handshake on ${UNOQ_LAN_IP}:8883 (ca.crt verified, untrusted rejected) and LAN endpoints ok."

  # 4. Internal Gateway health, SQLite DB, and Docker DNS/TCP to mosquitto & influxdb
  docker exec unoq_gateway python -c "
import json, socket, urllib.request
r = urllib.request.urlopen('http://127.0.0.1:8090/health', timeout=3)
assert r.status == 200, r.status
data = json.loads(r.read().decode())
assert data.get('status') == 'ok', data
for host, port in (('mosquitto', 1883), ('mosquitto', 8883), ('influxdb', 8086)):
    with socket.create_connection((host, port), timeout=3):
        pass
" || die "Gateway internal health or network connectivity verification failed."
  test -f "${REPO_ROOT}/unoQ_gateway/data/gateway.db" || die "Gateway SQLite DB was not initialized."
  log_info "  [OK] Gateway internal /health, SQLite DB, and Docker DNS/TCP (mosquitto:1883/8883, influxdb:8086) verified."
}

main() {
  log_info "Starting UNO Q Stage 1 deployment (LAN + Mosquitto TLS ${UNOQ_LAN_IP}:8883) from: ${REPO_ROOT}"
  validate_system
  prepare_directories
  validate_lan_ip_assigned
  ensure_env_file
  validate_lan_ip_and_ports
  ensure_mosquitto_tls_certs
  pull_pinned_images
  deploy_and_verify

  log_info "UNO Q Stage 1 deployment with Mosquitto TLS completed successfully."
  log_info "Environment file (mode 0600, excluded from Git)   : ${ENV_FILE}"
  log_info "ESP32 public CA certificate (embed in firmware)    : ${MOSQUITTO_CERTS_DIR}/ca.crt"
}

main "$@"
