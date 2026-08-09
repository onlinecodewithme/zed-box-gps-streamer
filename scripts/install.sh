#!/usr/bin/env bash
# ══════════════════════════════════════════════════════════════
# GPS Streamer — Installation Script
# ══════════════════════════════════════════════════════════════
#
# Installs dependencies, configures permissions, and sets up
# the GPS Streamer as a systemd service that starts on boot.
#
# Usage:
#   chmod +x scripts/install.sh
#   sudo scripts/install.sh
#
# ══════════════════════════════════════════════════════════════

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
SERVICE_NAME="gps-streamer"
SERVICE_SRC="${PROJECT_DIR}/systemd/${SERVICE_NAME}.service"
SYSTEMD_DIR="/etc/systemd/system"
USER_NAME="${SUDO_USER:-x4}"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
BOLD='\033[1m'
NC='\033[0m'

info()  { echo -e "${CYAN}[INFO]${NC}  $*"; }
ok()    { echo -e "${GREEN}[ OK ]${NC}  $*"; }
warn()  { echo -e "${YELLOW}[WARN]${NC}  $*"; }
error() { echo -e "${RED}[FAIL]${NC} $*"; exit 1; }

echo ""
echo -e "${BOLD}══════════════════════════════════════════════════════${NC}"
echo -e "${BOLD}  GPS Coordinate Streamer — Installer v1.0.0${NC}"
echo -e "${BOLD}══════════════════════════════════════════════════════${NC}"
echo ""

# ─── Pre-flight checks ──────────────────────────────────────

if [[ $EUID -ne 0 ]]; then
    error "This script must be run as root: sudo $0"
fi

if [[ ! -f "${PROJECT_DIR}/requirements.txt" ]]; then
    error "Cannot find requirements.txt in ${PROJECT_DIR}"
fi

# ─── Step 1: Install Python dependencies ────────────────────

info "Installing Python dependencies..."
pip3 install -r "${PROJECT_DIR}/requirements.txt" --quiet 2>&1 | tail -3
ok "Python dependencies installed"

# ─── Step 2: User permissions ────────────────────────────────

if id -nG "$USER_NAME" | grep -qw dialout; then
    ok "User '${USER_NAME}' already in dialout group"
else
    info "Adding user '${USER_NAME}' to dialout group..."
    usermod -aG dialout "$USER_NAME"
    ok "User added to dialout group (session re-login may be required)"
fi

# ─── Step 3: Install and start gpsd service ─────────────────

GPSD_SERVICE_SRC="${PROJECT_DIR}/systemd/gpsd.service"

info "Setting up gpsd systemd service..."

# Kill any standalone gpsd process (not managed by systemd)
if pgrep -x gpsd &>/dev/null; then
    if ! systemctl is-active --quiet gpsd 2>/dev/null; then
        info "Stopping standalone gpsd process..."
        killall gpsd 2>/dev/null || true
        sleep 1
        ok "Standalone gpsd stopped"
    fi
fi

# Install gpsd.service unit
if [[ -f "${GPSD_SERVICE_SRC}" ]]; then
    cp "${GPSD_SERVICE_SRC}" "${SYSTEMD_DIR}/gpsd.service"
    systemctl daemon-reload
    systemctl enable gpsd.service
    ok "gpsd systemd service installed and enabled at boot"
fi

# Start gpsd
if systemctl is-active --quiet gpsd 2>/dev/null; then
    ok "gpsd is running"
else
    info "Starting gpsd via systemd..."
    systemctl start gpsd 2>/dev/null && ok "gpsd started" || warn "Could not start gpsd — check /dev/ttyACM0"
fi

# ─── Step 4: Install systemd service ────────────────────────

info "Installing systemd service '${SERVICE_NAME}'..."

# Stop existing service if running
if systemctl is-active --quiet "${SERVICE_NAME}" 2>/dev/null; then
    info "Stopping existing ${SERVICE_NAME} service..."
    systemctl stop "${SERVICE_NAME}"
fi

cp "${SERVICE_SRC}" "${SYSTEMD_DIR}/${SERVICE_NAME}.service"
systemctl daemon-reload
systemctl enable "${SERVICE_NAME}.service"
ok "Systemd service installed and enabled at boot"

# ─── Step 5: Start the service ──────────────────────────────

info "Starting ${SERVICE_NAME} service..."
systemctl start "${SERVICE_NAME}.service"

# Wait a moment and check status
sleep 2
if systemctl is-active --quiet "${SERVICE_NAME}"; then
    ok "GPS Streamer is running!"
else
    warn "Service may have failed to start. Check: journalctl -u ${SERVICE_NAME} -n 30"
fi

# ─── Step 6: Firewall (optional) ────────────────────────────

if command -v ufw &>/dev/null; then
    info "Configuring firewall rules..."
    ufw allow 5555/tcp comment "GPS Streamer ZMQ PUB" 2>/dev/null || true
    ufw allow 8080/tcp comment "GPS Streamer HTTP/WS" 2>/dev/null || true
    ok "Firewall rules added (ports 5555, 8080)"
fi

# ─── Summary ────────────────────────────────────────────────

LOCAL_IP=$(hostname -I | awk '{print $1}')

echo ""
echo -e "${BOLD}══════════════════════════════════════════════════════${NC}"
echo -e "${GREEN}${BOLD}  Installation Complete!${NC}"
echo -e "${BOLD}══════════════════════════════════════════════════════${NC}"
echo ""
echo -e "  ${BOLD}Service Management:${NC}"
echo "    sudo systemctl status  ${SERVICE_NAME}"
echo "    sudo systemctl restart ${SERVICE_NAME}"
echo "    sudo systemctl stop    ${SERVICE_NAME}"
echo "    journalctl -u ${SERVICE_NAME} -f"
echo ""
echo -e "  ${BOLD}Access Points:${NC}"
echo "    Dashboard:  http://${LOCAL_IP}:8080"
echo "    REST API:   http://${LOCAL_IP}:8080/api/position"
echo "    WebSocket:  ws://${LOCAL_IP}:8080/ws/stream"
echo "    ZeroMQ:     tcp://${LOCAL_IP}:5555"
echo "    API Docs:   http://${LOCAL_IP}:8080/docs"
echo ""
echo -e "${BOLD}══════════════════════════════════════════════════════${NC}"
