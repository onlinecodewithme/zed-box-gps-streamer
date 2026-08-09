#!/usr/bin/env bash
# ══════════════════════════════════════════════════════════════
# GPS Streamer — Uninstall Script
# ══════════════════════════════════════════════════════════════
#
# Stops and removes the GPS Streamer systemd service.
# Does NOT remove the project files or Python dependencies.
#
# Usage:
#   sudo scripts/uninstall.sh
#
# ══════════════════════════════════════════════════════════════

set -euo pipefail

SERVICE_NAME="gps-streamer"
SYSTEMD_DIR="/etc/systemd/system"

RED='\033[0;31m'
GREEN='\033[0;32m'
CYAN='\033[0;36m'
BOLD='\033[1m'
NC='\033[0m'

info()  { echo -e "${CYAN}[INFO]${NC}  $*"; }
ok()    { echo -e "${GREEN}[ OK ]${NC}  $*"; }

if [[ $EUID -ne 0 ]]; then
    echo -e "${RED}[FAIL]${NC} This script must be run as root: sudo $0"
    exit 1
fi

echo ""
echo -e "${BOLD}Uninstalling GPS Streamer service...${NC}"
echo ""

if systemctl is-active --quiet "${SERVICE_NAME}" 2>/dev/null; then
    info "Stopping ${SERVICE_NAME}..."
    systemctl stop "${SERVICE_NAME}"
    ok "Service stopped"
fi

if systemctl is-enabled --quiet "${SERVICE_NAME}" 2>/dev/null; then
    info "Disabling ${SERVICE_NAME}..."
    systemctl disable "${SERVICE_NAME}"
    ok "Service disabled"
fi

if [[ -f "${SYSTEMD_DIR}/${SERVICE_NAME}.service" ]]; then
    info "Removing service file..."
    rm -f "${SYSTEMD_DIR}/${SERVICE_NAME}.service"
    systemctl daemon-reload
    ok "Service file removed"
fi

echo ""
echo -e "${GREEN}${BOLD}GPS Streamer service uninstalled.${NC}"
echo "Project files in $(pwd) have NOT been removed."
echo ""
