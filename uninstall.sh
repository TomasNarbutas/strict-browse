#!/usr/bin/env bash
set -euo pipefail

remove_user_file() {
  local source="$1" relative="$2" reference recorded="" digest path
  if [[ -f "${manifest}" ]]; then
    while IFS=' ' read -r digest path; do
      if [[ "${path}" == "${relative}" ]]; then recorded="${digest}"; fi
    done < "${manifest}"
    [[ -n "${recorded}" ]] || return 0
  elif [[ "${relative}" == .local/bin/mpv ]]; then
    # Generic filename: never infer ownership of a legacy mpv file.
    return 0
  fi
  reference="${INSTALL_DIR}/${source}"
  if [[ ! -f "${reference}" ]]; then reference="${CODE_DIR}/${source}"; fi
  sudo -u "${USER_NAME}" bash -c '
    [[ ! -L "$2" && -f "$2" ]] || exit 0
    if [[ -n "$3" ]]; then
      digest="$(sha256sum -- "$2")" || exit 1
      [[ "${digest%% *}" == "$3" ]] || exit 0
    else
      cmp -s -- "$1" "$2" || exit 0
    fi
    rm -- "$2"
  ' bash "${reference}" "${USER_HOME}/${relative}" "${recorded}"
}

remove_youtube_files() {
  remove_user_file systemd/strict-browse-youtube-list.desktop 'Desktop/Youtube whitelist.desktop'
  remove_user_file systemd/strict-browse-youtube-list.desktop .local/share/applications/strict-browse-youtube-list.desktop
  local helper
  for helper in yts yts-add whitelist mpv; do
    remove_user_file "terminal/${helper}" ".local/bin/${helper}"
  done
}

[[ "${BASH_SOURCE[0]}" == "$0" ]] || return 0

INSTALL_DIR="/opt/strict-browse"
STATE_DIR="/var/lib/strict-browse"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
USER_NAME="${SUDO_USER:-${USER}}"
USER_HOME="$(getent passwd "${USER_NAME}" | cut -d: -f6)"
UNIT="/etc/systemd/system/strict-browse-enforcer.service"

if [[ "${EUID}" -ne 0 ]]; then
  echo "Run with sudo: sudo ./uninstall.sh" >&2
  exit 1
fi
trap 'echo "Strict Browse uninstall stopped at line ${LINENO}; see the error above." >&2' ERR

if [[ -f "${STATE_DIR}/config.json" ]]; then
  mode="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1])).get("mode","free"))' "${STATE_DIR}/config.json")"
  if [[ "${mode}" == "strict" ]]; then
    echo "Cannot uninstall while strict working mode is active." >&2
    echo "Log out, choose Free at the gate, then uninstall." >&2
    exit 1
  fi
fi

if [[ -f "${UNIT}" ]]; then
  systemctl disable --now strict-browse-enforcer.service
fi

CODE_DIR="${SCRIPT_DIR}"
if [[ ! -d "${CODE_DIR}/strict_browse" ]]; then CODE_DIR="${INSTALL_DIR}"; fi
(cd "${CODE_DIR}" && PYTHONPATH="${CODE_DIR}" python3 -c '
from strict_browse.enforcer.apply_engine import teardown
from strict_browse.enforcer.firefox_policy import remove_firefox_policies
teardown()
remove_firefox_policies()
')

if [[ -f "${STATE_DIR}/dnsmasq-original" ]]; then
  mapfile -t dnsmasq_original < "${STATE_DIR}/dnsmasq-original"
  if [[ "${dnsmasq_original[0]}" != masked* ]]; then
    systemctl unmask dnsmasq.service
    if [[ "${dnsmasq_original[1]}" == yes ]]; then
      systemctl start dnsmasq.service
    fi
  else
    echo "Leaving the pre-existing dnsmasq.service mask unchanged." >&2
  fi
elif [[ "$(systemctl is-enabled dnsmasq.service 2>/dev/null || true)" == masked* ]]; then
  echo "Leaving dnsmasq.service masked: no record of its original state." >&2
fi

if [[ -n "${USER_HOME}" ]]; then
  manifest="${STATE_DIR}/user-files-$(id -u "${USER_NAME}")"
  remove_user_file systemd/strict-browse-gate.desktop .config/autostart/strict-browse-gate.desktop
  remove_user_file systemd/strict-browse-gate-shortcut.desktop 'Desktop/Strict Browse Gate.desktop'
  remove_user_file systemd/strict-browse-gate-shortcut.desktop .local/share/applications/strict-browse-gate.desktop
  remove_user_file systemd/strict-browse-lockdown-shortcut.desktop Desktop/Lockdown.desktop
  remove_user_file systemd/strict-browse-lockdown-shortcut.desktop .local/share/applications/strict-browse-lockdown.desktop
  remove_youtube_files
fi
if [[ "$(readlink /usr/local/bin/strict-browse || true)" == "${INSTALL_DIR}/bin/strict-browse" ]]; then
  rm -f /usr/local/bin/strict-browse
fi
rm -f "${UNIT}"
systemctl daemon-reload
chattr -i "${STATE_DIR}/config.json" 2>/dev/null || true
rm -rf "${INSTALL_DIR}" "${STATE_DIR}" /run/strict-browse

echo "Strict Browse uninstalled."
