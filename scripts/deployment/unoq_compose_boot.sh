#!/usr/bin/env bash
# Wait for Docker and the configured UNO Q LAN IP (default 192.168.68.129) at boot,
# then bring up the Docker Compose stack cleanly.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
COMPOSE_DIR="${REPO_ROOT}/unoQ_docker/compose"
COMPOSE_FILE="${COMPOSE_DIR}/compose.yaml"
ENV_FILE="${COMPOSE_DIR}/.env"
TARGET_IP="${UNOQ_LAN_IP:-192.168.68.129}"
MAX_WAIT_SEC="${UNOQ_BOOT_WAIT_SEC:-120}"

if [[ -f "$ENV_FILE" ]]; then
  env_ip="$(grep -E '^GATEWAY_HOST_BIND=' "$ENV_FILE" | head -n1 | cut -d'=' -f2- | tr -d '[:space:]' || true)"
  if [[ -n "$env_ip" && "$env_ip" != "127.0.0.1" ]]; then
    TARGET_IP="$env_ip"
  fi
fi

echo "[unoq-boot] Waiting up to ${MAX_WAIT_SEC}s for Docker and LAN IP ${TARGET_IP}..."
deadline=$(( $(date +%s) + MAX_WAIT_SEC ))

while [[ "$(date +%s)" -le "$deadline" ]]; do
  if docker info >/dev/null 2>&1 && ip -4 -o addr show | grep -qE "\\b${TARGET_IP}/"; then
    echo "[unoq-boot] Docker and ${TARGET_IP} are ready; starting Compose stack..."
    exec docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" up -d --remove-orphans
  fi
  sleep 2
done

echo "[unoq-boot] ERROR: Timed out waiting for Docker or ${TARGET_IP}." >&2
exit 1
