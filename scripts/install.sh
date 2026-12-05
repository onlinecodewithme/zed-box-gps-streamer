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
# Environment overrides:
#   GPS_SERVICE_USER   User the service runs as (default: $SUDO_USER)
#   GPSD_MODE          auto | systemd | skip   (default: auto)
#                        auto    — skip gpsd.service if gpsd is already
#                                  launched elsewhere (root cron @reboot,
#                                  or an existing systemd unit)
#                        systemd — always install the bundled gpsd.service
#                        skip    — never touch gpsd
#
# ══════════════════════════════════════════════════════════════

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
SERVICE_NAME="gps-streamer"
SERVICE_SRC="${PROJECT_DIR}/systemd/${SERVICE_NAME}.service"
SYSTEMD_DIR="/etc/systemd/system"
USER_NAME="${GPS_SERVICE_USER:-${SUDO_USER:-}}"
GPSD_MODE="${GPSD_MODE:-auto}"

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

if [[ -z "${USER_NAME}" || "${USER_NAME}" == "root" ]]; then
    error "Cannot determine service user. Run via sudo from the target user, or set GPS_SERVICE_USER=<user>"
fi

if ! id "${USER_NAME}" &>/dev/null; then
    error "User '${USER_NAME}' does not exist"
fi

GROUP_NAME="$(id -gn "${USER_NAME}")"
PYTHON_BIN="$(command -v python3)" || error "python3 not found"

case "${GPSD_MODE}" in
    auto|systemd|skip) ;;
    *) error "Invalid GPSD_MODE='${GPSD_MODE}' (expected auto|systemd|skip)" ;;
esac

info "Service user: ${USER_NAME}:${GROUP_NAME}"
info "Project dir:  ${PROJECT_DIR}"
info "Python:       ${PYTHON_BIN}"

# ─── Step 1: Install Python dependencies ────────────────────

# Installed into the service user's ~/.local (not system-wide as root) so
# packages already present for that user are reused and nothing else on a
# shared host gets upgraded underneath it.
info "Installing Python dependencies for '${USER_NAME}' (pip --user)..."
sudo -u "${USER_NAME}" -H "${PYTHON_BIN}" -m pip install --user \
    -r "${PROJECT_DIR}/requirements.txt" --quiet 2>&1 | tail -3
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

if [[ "${GPSD_MODE}" == "auto" ]]; then
    # gpsd launched by root cron (@reboot) — installing gpsd.service as well
    # would start a second gpsd at boot competing for the port and device.
    if crontab -l -u root 2>/dev/null | grep -v '^\s*#' | grep -q 'gpsd'; then
        info "gpsd is launched from root crontab — leaving it as is"
        GPSD_MODE="skip"
    elif systemctl is-enabled --quiet gpsd.service 2>/dev/null \
      || systemctl is-enabled --quiet gpsd.socket 2>/dev/null; then
        info "gpsd already managed by an existing systemd unit — leaving it as is"
        GPSD_MODE="skip"
    else
        GPSD_MODE="systemd"
    fi
fi

if [[ "${GPSD_MODE}" == "skip" ]]; then
    if pgrep -x gpsd &>/dev/null; then
        ok "gpsd is running (managed outside this installer)"
    else
        warn "gpsd is not running — streamer will keep retrying until it is"
    fi
else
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
fi

# ─── Step 4: Install systemd service ────────────────────────

info "Installing systemd service '${SERVICE_NAME}'..."

# Stop existing service if running
if systemctl is-active --quiet "${SERVICE_NAME}" 2>/dev/null; then
    info "Stopping existing ${SERVICE_NAME} service..."
    systemctl stop "${SERVICE_NAME}"
fi

# Render the template unit with this host's user, paths and interpreter
sed -e "s|@USER@|${USER_NAME}|g" \
    -e "s|@GROUP@|${GROUP_NAME}|g" \
    -e "s|@PROJECT_DIR@|${PROJECT_DIR}|g" \
    -e "s|@PYTHON@|${PYTHON_BIN}|g" \
    "${SERVICE_SRC}" > "${SYSTEMD_DIR}/${SERVICE_NAME}.service"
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
