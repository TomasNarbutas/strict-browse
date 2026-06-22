#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_DIR="/opt/strict-browse"
STATE_DIR="/var/lib/strict-browse"
USER_NAME="${SUDO_USER:-${USER}}"
USER_HOME="$(getent passwd "${USER_NAME}" | cut -d: -f6)"
AUTOSTART_DIR="${USER_HOME}/.config/autostart"
SUDOERS_FILE="/etc/sudoers.d/strict-browse"
POLICY_DIR="/usr/lib/firefox/distribution"

if [[ "${EUID}" -ne 0 ]]; then
    echo "Run with sudo: sudo ./install.sh" >&2
    exit 1
fi

REQUIRED_PACKAGES=(python3 python3-tk dnsmasq nftables ipset)

apt_locked() {
    fuser /var/lib/dpkg/lock-frontend >/dev/null 2>&1 || \
        fuser /var/lib/apt/lists/lock >/dev/null 2>&1 || \
        fuser /var/lib/dpkg/lock >/dev/null 2>&1
}

missing_packages() {
    local pkg missing=()
    for pkg in "${REQUIRED_PACKAGES[@]}"; do
        if ! dpkg -s "${pkg}" >/dev/null 2>&1; then
            missing+=("${pkg}")
        fi
    done
    printf '%s\n' "${missing[@]}"
}

show_apt_blocker() {
    echo "apt is busy — another package manager process is running." >&2
    if command -v fuser >/dev/null 2>&1; then
        local pid
        pid="$(fuser /var/lib/dpkg/lock-frontend 2>/dev/null | tr -d ' ' | awk '{print $1}')"
        if [[ -n "${pid}" ]] && ps -p "${pid}" -o pid=,cmd= >/dev/null 2>&1; then
            echo "Lock holder: $(ps -p "${pid}" -o pid=,cmd=)" >&2
        fi
    fi
    echo "Wait for it to finish, then run: sudo ./install.sh" >&2
    echo "To inspect: ps aux | grep -E 'apt|dpkg'" >&2
}

install_dependencies() {
    if [[ "${SKIP_DEPS:-0}" == "1" ]]; then
        echo "Skipping dependency install (SKIP_DEPS=1)."
        return
    fi

    mapfile -t missing < <(missing_packages)
    if [[ "${#missing[@]}" -eq 0 ]]; then
        echo "Dependencies already installed."
        return
    fi

    echo "Installing dependencies: ${missing[*]}"

    if apt_locked; then
        show_apt_blocker
        echo "" >&2
        echo "Install the packages manually once apt is free:" >&2
        echo "  sudo apt-get update && sudo apt-get install -y ${missing[*]}" >&2
        echo "Then rerun: sudo SKIP_DEPS=1 ./install.sh" >&2
        exit 1
    fi

    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq
    apt-get install -y "${missing[@]}"
}

disable_system_dnsmasq() {
    if dpkg -s dnsmasq >/dev/null 2>&1; then
        # System dnsmasq conflicts with systemd-resolved on port 53.
        # strict-browse starts its own dnsmasq instance when enforcing rules.
        systemctl disable --now dnsmasq.service 2>/dev/null || true
        systemctl mask dnsmasq.service 2>/dev/null || true
    fi
}

install_dependencies
disable_system_dnsmasq

echo "Installing strict-browse to ${INSTALL_DIR}..."
rm -rf "${INSTALL_DIR}"
mkdir -p "${INSTALL_DIR}"
cp -a "${SCRIPT_DIR}/gate" "${INSTALL_DIR}/"
cp -a "${SCRIPT_DIR}/enforcer" "${INSTALL_DIR}/"
cp -a "${SCRIPT_DIR}/systemd" "${INSTALL_DIR}/"
cp -a "${SCRIPT_DIR}/firefox-extension" "${INSTALL_DIR}/"

chmod +x "${INSTALL_DIR}/enforcer/apply.sh"
chmod +x "${INSTALL_DIR}/enforcer/watchdog.sh"
chmod +x "${INSTALL_DIR}/enforcer/run-services.sh"
chmod +x "${INSTALL_DIR}/enforcer/config_server.py"
chmod +x "${INSTALL_DIR}/enforcer/session-guard.sh"
chmod +x "${INSTALL_DIR}/enforcer/gate-apply.sh"
chmod +x "${INSTALL_DIR}/enforcer/install_firefox_policy.py"
chmod +x "${INSTALL_DIR}/gate/main.py"
chmod +x "${SCRIPT_DIR}/tests/verify_install.sh" 2>/dev/null || true

mkdir -p "${STATE_DIR}"
if [[ ! -f "${STATE_DIR}/config.json" ]]; then
    echo '{"mode":"free","list_type":"whitelist","domains":[]}' > "${STATE_DIR}/config.json"
    chmod 644 "${STATE_DIR}/config.json"
fi

echo "Configuring sudoers..."
cat > "${SUDOERS_FILE}" <<EOF
${USER_NAME} ALL=(root) NOPASSWD: ${INSTALL_DIR}/enforcer/gate-open.sh
${USER_NAME} ALL=(root) NOPASSWD: ${INSTALL_DIR}/enforcer/gate-apply.sh
Defaults:${USER_NAME} !requiretty
EOF
chmod 440 "${SUDOERS_FILE}"
visudo -cf "${SUDOERS_FILE}"

echo "Installing systemd service..."
cp "${INSTALL_DIR}/systemd/strict-browse-enforcer.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable strict-browse-enforcer.service
systemctl restart strict-browse-enforcer.service || systemctl start strict-browse-enforcer.service

echo "Installing login autostart for ${USER_NAME}..."
mkdir -p "${AUTOSTART_DIR}"
cp "${INSTALL_DIR}/systemd/strict-browse-gate.desktop" "${AUTOSTART_DIR}/strict-browse-gate.desktop"
chown "${USER_NAME}:${USER_NAME}" "${AUTOSTART_DIR}/strict-browse-gate.desktop"

echo "Installing Firefox companion extension policy..."
mkdir -p "${POLICY_DIR}"
EXT_XPI="${INSTALL_DIR}/firefox-extension.xpi"
rm -f "${EXT_XPI}"
(cd "${INSTALL_DIR}/firefox-extension" && zip -r "${EXT_XPI}" .)

python3 "${INSTALL_DIR}/enforcer/install_firefox_policy.py" "${EXT_XPI}" "${POLICY_DIR}/policies.json"

echo ""
echo "Strict Browse installed successfully."
echo "Log out and back in (or reboot) to see the mode picker at login."
echo ""
echo "Firefox extension installed via enterprise policy (requires Firefox restart)."
