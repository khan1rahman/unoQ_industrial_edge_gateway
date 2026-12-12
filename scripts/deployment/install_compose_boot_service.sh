#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SERVICE_SRC="${SCRIPT_DIR}/unoq-compose-boot.service"
SERVICE_DST="/etc/systemd/system/unoq-compose-boot.service"

if [[ "$(uname -s)" != "Linux" ]]; then
  echo "ERROR: Must be run on UNO Q Debian Linux." >&2
  exit 1
fi

sudo install -m 0644 "$SERVICE_SRC" "$SERVICE_DST"
sudo systemctl daemon-reload
sudo systemctl enable unoq-compose-boot.service
sudo systemctl start unoq-compose-boot.service
sudo systemctl status unoq-compose-boot.service --no-pager
