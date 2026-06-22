#!/bin/bash
# Open a one-time gate session. Prints auth token to stdout for the gate UI.
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=session-guard.sh
source "${DIR}/session-guard.sh"

TOKEN_FILE="${RUN_DIR}/gate.token"
AUTOSTART_FILE="${1:-}"

if [[ "${EUID}" -ne 0 ]]; then
    echo "gate-open.sh must run as root" >&2
    exit 1
fi

refuse_if_gate_session_closed

mkdir -p "${RUN_DIR}"
chmod 755 "${RUN_DIR}"

restore_gate_ui_access

token="$(openssl rand -hex 24)"
printf '%s' "${token}" > "${TOKEN_FILE}"
chmod 600 "${TOKEN_FILE}"

chattr -i "${CONFIG_FILE}" 2>/dev/null || true
if [[ -n "${AUTOSTART_FILE}" && -f "${AUTOSTART_FILE}" ]]; then
    chattr -i "${AUTOSTART_FILE}" 2>/dev/null || true
fi

printf '%s' "${token}"
