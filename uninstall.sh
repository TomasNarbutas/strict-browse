#!/usr/bin/env bash
set -euo pipefail

INSTALL_DIR="/opt/strict-browse"
STATE_DIR="/var/lib/strict-browse"
USER_HOME="$(getent passwd "${SUDO_USER:-${USER}}" | cut -d: -f6)"
RESOLVED_DROPIN="/etc/systemd/resolved.conf.d/strict-browse.conf"

if [[ "${EUID}" -ne 0 ]]; then
  echo "Run with sudo: sudo ./uninstall.sh" >&2
  exit 1
fi

if [[ -f "${STATE_DIR}/config.json" ]]; then
  mode="$(python3 -c 'import json; print(json.load(open("'"${STATE_DIR}/config.json"'")).get("mode","free"))')"
  if [[ "${mode}" == "strict" ]]; then
    echo "Cannot uninstall while strict working mode is active." >&2
    echo "Log out, choose Free at the gate, then uninstall." >&2
    exit 1
  fi
fi

chattr -i "${STATE_DIR}/config.json" 2>/dev/null || true

systemctl disable --now strict-browse-enforcer.service 2>/dev/null || true
rm -f /etc/systemd/system/strict-browse-enforcer.service
systemctl daemon-reload

if [[ -x "${INSTALL_DIR}/bin/strict-browse" ]]; then
  echo '{"mode":"free","list_type":"whitelist","domains":[]}' > "${STATE_DIR}/config.json"
  PYTHONPATH="${INSTALL_DIR}" python3 -c 'from strict_browse.enforcer import apply_engine; apply_engine.apply_free()'
fi

rm -f "${USER_HOME}/.config/autostart/strict-browse-gate.desktop"
rm -f "${USER_HOME}/Desktop/Strict Browse Gate.desktop"
rm -f "${USER_HOME}/.local/share/applications/strict-browse-gate.desktop"
rm -f /usr/local/bin/strict-browse
rm -rf "${INSTALL_DIR}" "${STATE_DIR}" /run/strict-browse
rm -f "${RESOLVED_DROPIN}"
systemctl restart systemd-resolved 2>/dev/null || true

echo "Strict Browse uninstalled."
