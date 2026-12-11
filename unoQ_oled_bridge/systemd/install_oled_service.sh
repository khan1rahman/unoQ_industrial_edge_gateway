#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SERVICE_SRC="${SCRIPT_DIR}/unoq-oled-bridge.service"
SERVICE_DST="/etc/systemd/system/unoq-oled-bridge.service"

if [[ "$(uname -s)" != "Linux" ]]; then
  echo "ERROR: Must be run on UNO Q Debian Linux." >&2
  exit 1
fi

if [[ ! -f "$SERVICE_SRC" ]]; then
  echo "ERROR: Missing service unit at ${SERVICE_SRC}" >&2
  exit 1
fi

sudo install -m 0644 "$SERVICE_SRC" "$SERVICE_DST"
sudo systemctl daemon-reload
sudo systemctl enable unoq-oled-bridge.service
sudo systemctl restart unoq-oled-bridge.service
sudo systemctl status unoq-oled-bridge.service --no-pager
