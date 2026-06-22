#!/bin/bash
# Shared helpers for one-gate-per-login-session enforcement.

RUN_DIR="/run/strict-browse"
INSTALL_DIR="/opt/strict-browse"
CONFIG_FILE="/var/lib/strict-browse/config.json"
LOCK_FILE="${RUN_DIR}/locked"

session_id() {
    if [[ -n "${SUDO_USER:-}" ]]; then
        local user="${SUDO_USER}"
    else
        local user="${USER:-root}"
    fi

    if [[ -n "${XDG_SESSION_ID:-}" ]]; then
        echo "${XDG_SESSION_ID}"
        return
    fi

    loginctl list-sessions --no-legend 2>/dev/null | awk -v user="${user}" '$3 == user { print $1; exit }'
}

gate_session_marker() {
    local sid
    sid="$(session_id)"
    if [[ -z "${sid}" ]]; then
        sid="unknown"
    fi
    echo "${RUN_DIR}/gate-used-${sid}"
}

is_strict_mode_active() {
    if [[ -f "${LOCK_FILE}" ]]; then
        return 0
    fi
    if [[ -f "${CONFIG_FILE}" ]]; then
        python3 -c 'import json,sys; sys.exit(0 if json.load(open(sys.argv[1])).get("mode")=="strict" else 1)' "${CONFIG_FILE}" 2>/dev/null
        return $?
    fi
    return 1
}

gate_session_already_used() {
    [[ -f "$(gate_session_marker)" ]]
}

refuse_if_gate_session_closed() {
    if gate_session_already_used; then
        echo "Restrictions can only be changed once per login session." >&2
        echo "Log out or reboot to open the gate again." >&2
        exit 1
    fi
}

mark_gate_session_used() {
    local marker
    marker="$(gate_session_marker)"
    mkdir -p "${RUN_DIR}"
    touch "${marker}"
    chmod 444 "${marker}"
}

restore_gate_ui_access() {
    if [[ ! -d "${INSTALL_DIR}/gate" ]]; then
        return 0
    fi
    find "${INSTALL_DIR}/gate" -type f -name '*.py' -exec chmod 644 {} \; 2>/dev/null || true
    chmod 755 "${INSTALL_DIR}/gate" 2>/dev/null || true
}

lock_gate_ui_access() {
    if [[ ! -d "${INSTALL_DIR}/gate" ]]; then
        return 0
    fi
    find "${INSTALL_DIR}/gate" -type f -name '*.py' -exec chmod 000 {} \; 2>/dev/null || true
}
