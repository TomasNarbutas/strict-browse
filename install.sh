#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_DIR="/opt/strict-browse"
STATE_DIR="/var/lib/strict-browse"
USER_NAME="${SUDO_USER:-${USER}}"
USER_HOME="$(getent passwd "${USER_NAME}" | cut -d: -f6)"
AUTOSTART_DIR="${USER_HOME}/.config/autostart"
POLICY_DIR="/usr/lib/firefox/distribution"

REQUIRED_PACKAGES=(
  python3 python3-gi gir1.2-gtk-4.0 gir1.2-adw-1
  dnsmasq nftables ipset
)

if [[ "${EUID}" -ne 0 ]]; then
  echo "Run with sudo: sudo ./install.sh" >&2
  exit 1
fi

cleanup_legacy() {
  systemctl disable --now strict-browse-enforcer.service 2>/dev/null || true
  rm -f /etc/sudoers.d/strict-browse /etc/sudoers.d/zz-strict-browse-tamper
  rm -f /etc/polkit-1/rules.d/zz-strict-browse.rules
  chattr -i "${STATE_DIR}/config.json" 2>/dev/null || true
  for path in /etc/sudoers.d/zz-strict-browse-tamper \
    /etc/polkit-1/rules.d/zz-strict-browse.rules \
    "${STATE_DIR}/config.json"; do
    chattr -i "${path}" 2>/dev/null || true
  done
}

install_dependencies() {
  if [[ "${SKIP_DEPS:-0}" == "1" ]]; then
    return
  fi
  local missing=()
  local pkg
  for pkg in "${REQUIRED_PACKAGES[@]}"; do
    dpkg -s "${pkg}" >/dev/null 2>&1 || missing+=("${pkg}")
  done
  if [[ "${#missing[@]}" -eq 0 ]]; then
    echo "Dependencies already installed."
    return
  fi
  echo "Installing dependencies: ${missing[*]}"
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  apt-get install -y "${missing[@]}"
}

disable_system_dnsmasq() {
  if dpkg -s dnsmasq >/dev/null 2>&1; then
    systemctl disable --now dnsmasq.service 2>/dev/null || true
    systemctl mask dnsmasq.service 2>/dev/null || true
  fi
}

cleanup_legacy
install_dependencies
disable_system_dnsmasq

echo "Installing strict-browse v2 to ${INSTALL_DIR}..."
rm -rf "${INSTALL_DIR}"
mkdir -p "${INSTALL_DIR}"
cp -a "${SCRIPT_DIR}/strict_browse" "${INSTALL_DIR}/"
cp -a "${SCRIPT_DIR}/bin" "${INSTALL_DIR}/"
cp -a "${SCRIPT_DIR}/firefox-extension" "${INSTALL_DIR}/"
cp -a "${SCRIPT_DIR}/systemd" "${INSTALL_DIR}/"
chown -R root:root "${INSTALL_DIR}"
chmod +x "${INSTALL_DIR}/bin/"*

mkdir -p "${STATE_DIR}"
if [[ ! -f "${STATE_DIR}/config.json" ]]; then
  echo '{"mode":"free","list_type":"whitelist","domains":[]}' > "${STATE_DIR}/config.json"
fi
chmod 644 "${STATE_DIR}/config.json" 2>/dev/null || true
chattr -i "${STATE_DIR}/config.json" 2>/dev/null || true

cp "${SCRIPT_DIR}/uninstall.sh" "${INSTALL_DIR}/uninstall.sh"
chmod 500 "${INSTALL_DIR}/uninstall.sh"

echo "Installing systemd service..."
cp "${INSTALL_DIR}/systemd/strict-browse-enforcer.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable strict-browse-enforcer.service
systemctl restart strict-browse-enforcer.service

echo "Installing login autostart for ${USER_NAME}..."
mkdir -p "${AUTOSTART_DIR}"
cp "${INSTALL_DIR}/systemd/strict-browse-gate.desktop" "${AUTOSTART_DIR}/strict-browse-gate.desktop"
chown "${USER_NAME}:${USER_NAME}" "${AUTOSTART_DIR}/strict-browse-gate.desktop"

echo "Installing desktop shortcut for ${USER_NAME}..."
DESKTOP_DIR="$(getent passwd "${USER_NAME}" | cut -d: -f6)/Desktop"
APPLICATIONS_DIR="$(getent passwd "${USER_NAME}" | cut -d: -f6)/.local/share/applications"
mkdir -p "${DESKTOP_DIR}" "${APPLICATIONS_DIR}"
cp "${INSTALL_DIR}/systemd/strict-browse-gate-shortcut.desktop" "${DESKTOP_DIR}/Strict Browse Gate.desktop"
cp "${INSTALL_DIR}/systemd/strict-browse-gate-shortcut.desktop" "${APPLICATIONS_DIR}/strict-browse-gate.desktop"
chown "${USER_NAME}:${USER_NAME}" "${DESKTOP_DIR}/Strict Browse Gate.desktop" "${APPLICATIONS_DIR}/strict-browse-gate.desktop"
chmod +x "${DESKTOP_DIR}/Strict Browse Gate.desktop" "${APPLICATIONS_DIR}/strict-browse-gate.desktop" 2>/dev/null || true
if command -v gio >/dev/null 2>&1; then
  sudo -u "${USER_NAME}" gio set "${DESKTOP_DIR}/Strict Browse Gate.desktop" metadata::trusted true 2>/dev/null || true
fi

echo "Installing Firefox companion extension policy..."
mkdir -p "${POLICY_DIR}"
EXT_XPI="${INSTALL_DIR}/firefox-extension.xpi"
rm -f "${EXT_XPI}"
(cd "${INSTALL_DIR}/firefox-extension" && zip -q -r "${EXT_XPI}" .)
python3 "${INSTALL_DIR}/strict_browse/enforcer/firefox_policy.py" "${EXT_XPI}" "${POLICY_DIR}/policies.json"

ln -sf "${INSTALL_DIR}/bin/strict-browse" /usr/local/bin/strict-browse 2>/dev/null || true

echo ""
echo "Strict Browse v2 installed."
echo "Log out and back in to see the gate on your primary monitor."
