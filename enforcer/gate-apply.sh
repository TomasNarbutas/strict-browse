#!/bin/bash
# Gate-only entry point for changing strict-browse mode during login.
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=session-guard.sh
source "${DIR}/session-guard.sh"

APPLY_SH="${DIR}/apply.sh"
TOKEN_FILE="${RUN_DIR}/gate.token"

if [[ "${EUID}" -ne 0 ]]; then
    echo "gate-apply.sh must run as root" >&2
    exit 1
fi

require_token() {
    local provided="$1"
    if [[ ! -f "${TOKEN_FILE}" ]]; then
        echo "Gate session is not open." >&2
        exit 1
    fi
    local expected
    expected="$(cat "${TOKEN_FILE}")"
    if [[ -z "${provided}" || "${provided}" != "${expected}" ]]; then
        echo "Invalid gate session token." >&2
        exit 1
    fi
}

consume_token() {
    rm -f "${TOKEN_FILE}"
}

refuse_if_gate_session_closed

token="${1:-}"
action="${2:-}"
require_token "${token}"

case "${action}" in
    read)
        "${APPLY_SH}" read
        ;;
    free)
        "${APPLY_SH}" free --from-gate
        consume_token
        mark_gate_session_used
        ;;
    strict)
        payload="${3:?missing json payload}"
        "${APPLY_SH}" strict "${payload}" --from-gate
        consume_token
        mark_gate_session_used
        ;;
    *)
        echo "usage: $0 <token> <read|free|strict> [json]" >&2
        exit 1
        ;;
esac
