#!/usr/bin/env bash
set -euo pipefail

INSTALL_DIR="/opt/strict-browse"
STATE_DIR="/var/lib/strict-browse"
USER_NAME="${SUDO_USER:-${USER}}"
USER_HOME="$(getent passwd "${USER_NAME}" | cut -d: -f6)"
SUDOERS_FILE="/etc/sudoers.d/strict-browse"
RESOLVED_DROPIN="/etc/systemd/resolved.conf.d/strict-browse.conf"

if [[ "${EUID}" -ne 0 ]]; then
    echo "Run with sudo: sudo ./uninstall.sh" >&2
    exit 1
fi

echo "Stopping services..."
systemctl disable --now strict-browse-enforcer.service 2>/dev/null || true
rm -f /etc/systemd/system/strict-browse-enforcer.service
systemctl daemon-reload

echo "Clearing rules..."
if [[ -x "${INSTALL_DIR}/enforcer/apply.sh" ]]; then
    "${INSTALL_DIR}/enforcer/apply.sh" free || true
fi

rm -f "${USER_HOME}/.config/autostart/strict-browse-gate.desktop"
rm -f "${SUDOERS_FILE}"
rm -rf "${INSTALL_DIR}"
rm -rf "${STATE_DIR}"
rm -f "${RESOLVED_DROPIN}"
rm -rf /run/strict-browse

systemctl restart systemd-resolved 2>/dev/null || true

echo "Strict Browse uninstalled."
