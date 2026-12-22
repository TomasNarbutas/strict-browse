#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_DIR="/opt/strict-browse"
STATE_DIR="/var/lib/strict-browse"
USER_NAME="${SUDO_USER:-${USER}}"
USER_HOME="$(getent passwd "${USER_NAME}" | cut -d: -f6)"
LAPTOP=0
case "$#:${1-}" in
  0:) ;;
  1:--laptop) LAPTOP=1 ;;
  *) echo "Usage: sudo ./install.sh [--laptop]" >&2; exit 2 ;;
esac

REQUIRED_PACKAGES=(
  python3 python3-gi gir1.2-gtk-4.0 gir1.2-adw-1
  dnsmasq nftables ipset
)

if [[ "${EUID}" -ne 0 ]]; then
  echo "Run with sudo: sudo ./install.sh [--laptop]" >&2
  exit 1
fi
[[ -n "${USER_HOME}" ]] || { echo "Cannot locate home for ${USER_NAME}." >&2; exit 1; }

cleanup_legacy() {
  if [[ -f /etc/systemd/system/strict-browse-enforcer.service ]]; then
    systemctl stop strict-browse-enforcer.service
  fi
  local path
  for path in /etc/sudoers.d/strict-browse /etc/sudoers.d/zz-strict-browse-tamper \
    /etc/polkit-1/rules.d/zz-strict-browse.rules \
    "${STATE_DIR}/config.json"; do
    chattr -i "${path}" 2>/dev/null || true
  done
  rm -f /etc/sudoers.d/strict-browse /etc/sudoers.d/zz-strict-browse-tamper
  rm -f /etc/polkit-1/rules.d/zz-strict-browse.rules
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
  local state active
  state="$(systemctl is-enabled dnsmasq.service 2>/dev/null || true)"
  [[ -n "${state}" && "${state}" != not-found ]] || return 0
  if [[ ! -f "${STATE_DIR}/dnsmasq-original" ]]; then
    active=no
    if systemctl is-active --quiet dnsmasq.service; then active=yes; fi
    if [[ "${state}" == masked* && "${active}" == yes ]]; then
      echo "Cannot safely take over from an active, already masked dnsmasq.service." >&2
      return 1
    fi
    printf '%s\n%s\n' "${state}" "${active}" > "${STATE_DIR}/dnsmasq-original"
  fi
  # Masking does not remove existing enablement links.
  if [[ "${state}" != masked* ]]; then
    systemctl mask --now dnsmasq.service
  fi
}

cleanup_legacy
install_dependencies
mkdir -p "${STATE_DIR}"
disable_system_dnsmasq

manifest="${STATE_DIR}/user-files-$(id -u "${USER_NAME}")"
if (( LAPTOP )); then
  CODE_DIR="${SCRIPT_DIR}"
  source "${SCRIPT_DIR}/uninstall.sh"
  remove_youtube_files
fi

echo "Installing strict-browse v2 to ${INSTALL_DIR}..."
rm -rf "${INSTALL_DIR}"
mkdir -p "${INSTALL_DIR}"
cp -a "${SCRIPT_DIR}/strict_browse" "${INSTALL_DIR}/"
cp -a "${SCRIPT_DIR}/bin" "${INSTALL_DIR}/"
cp -a "${SCRIPT_DIR}/systemd" "${INSTALL_DIR}/"
if (( LAPTOP )); then
  : > "${INSTALL_DIR}/laptop-profile"
else
  mkdir "${INSTALL_DIR}/terminal"
  for helper in yts yts-add whitelist mpv; do
    cp "${SCRIPT_DIR}/terminal/${helper}" "${INSTALL_DIR}/terminal/"
  done
fi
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
if ! systemctl restart strict-browse-enforcer.service ||
   ! (cd "${INSTALL_DIR}" && timeout 20s python3 -) <<'PY'
import socket
import time

from strict_browse.enforcer.api import request

socket.setdefaulttimeout(1)
while True:
    try:
        if request("status").get("ok") is True:
            break
    except (OSError, ValueError):
        pass
    time.sleep(0.25)
PY
then
  echo "Strict Browse enforcer did not become ready." >&2
  echo "See: sudo journalctl -u strict-browse-enforcer.service -n 50" >&2
  echo "To roll back: sudo ${INSTALL_DIR}/uninstall.sh" >&2
  exit 1
fi

echo "Installing user helpers and shortcuts for ${USER_NAME}..."
touch "${manifest}"
install_user_file() {
  local source="$1" relative="$2" mode="$3" destination
  destination="${USER_HOME}/${relative}"
  if sudo -u "${USER_NAME}" bash -c '
    set -e
    mkdir -p -- "$(dirname -- "$2")"
    [[ ! -e "$2" && ! -L "$2" ]]
    set -o noclobber
    cat -- "$1" > "$2"
    chmod "$3" -- "$2"
  ' bash "${INSTALL_DIR}/${source}" "${destination}" "${mode}"; then
    local digest
    digest="$(sha256sum -- "${INSTALL_DIR}/${source}")"
    printf '%s %s\n' "${digest%% *}" "${relative}" >> "${manifest}"
    if [[ "${relative}" == Desktop/* ]] && command -v gio >/dev/null 2>&1; then
      sudo -u "${USER_NAME}" gio set "${destination}" metadata::trusted true 2>/dev/null || true
    fi
  else
    echo "Skipped user file ${destination} (could not create without overwriting)." >&2
  fi
}
install_user_file systemd/strict-browse-gate.desktop .config/autostart/strict-browse-gate.desktop 644
install_user_file systemd/strict-browse-gate-shortcut.desktop 'Desktop/Strict Browse Gate.desktop' 755
install_user_file systemd/strict-browse-gate-shortcut.desktop .local/share/applications/strict-browse-gate.desktop 755
install_user_file systemd/strict-browse-lockdown-shortcut.desktop Desktop/Lockdown.desktop 755
install_user_file systemd/strict-browse-lockdown-shortcut.desktop .local/share/applications/strict-browse-lockdown.desktop 755
if (( ! LAPTOP )); then
  install_user_file systemd/strict-browse-youtube-list.desktop 'Desktop/Youtube whitelist.desktop' 755
  install_user_file systemd/strict-browse-youtube-list.desktop .local/share/applications/strict-browse-youtube-list.desktop 755
  for helper in yts yts-add whitelist mpv; do
    install_user_file "terminal/${helper}" ".local/bin/${helper}" 755
  done
fi

if [[ "$(readlink /usr/local/bin/strict-browse || true)" != "${INSTALL_DIR}/bin/strict-browse" ]] &&
   ! ln -sT "${INSTALL_DIR}/bin/strict-browse" /usr/local/bin/strict-browse; then
  echo "Warning: CLI shortcut /usr/local/bin/strict-browse was not installed; use ${INSTALL_DIR}/bin/strict-browse." >&2
fi

echo ""
echo "Strict Browse v2 installed."
echo "Log out and back in to see the gate on your primary monitor."
