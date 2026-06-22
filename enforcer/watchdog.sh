#!/bin/bash
# Watchdog: re-apply strict-browse rules if tampered with.

set -euo pipefail

APPLY_SH="/opt/strict-browse/enforcer/apply.sh"
CONFIG_FILE="/var/lib/strict-browse/config.json"
INTERVAL="${STRICT_BROWSE_WATCHDOG_INTERVAL:-30}"

log() {
    echo "[strict-browse-watchdog] $*"
}

should_enforce() {
    if [[ ! -f "${CONFIG_FILE}" ]]; then
        return 1
    fi
    python3 -c 'import json,sys; c=json.load(open(sys.argv[1])); sys.exit(0 if c.get("mode")=="strict" else 1)' "${CONFIG_FILE}"
}

dnsmasq_running() {
    pgrep -f "dnsmasq.*/run/strict-browse/dnsmasq.conf" >/dev/null 2>&1
}

config_server_running() {
    pgrep -f "config_server.py" >/dev/null 2>&1
}

nftables_present() {
    nft list table inet strict_browse >/dev/null 2>&1
}

while true; do
    if [[ -f /run/strict-browse/gate.token ]] && ! pgrep -f "/opt/strict-browse/gate/main.py" >/dev/null 2>&1; then
        log "Stale gate token found — re-locking session"
        rm -f /run/strict-browse/gate.token
        if should_enforce; then
            /opt/strict-browse/enforcer/apply.sh apply || true
        fi
    fi
    if should_enforce; then
        if ! dnsmasq_running || ! nftables_present || ! config_server_running; then
            log "Rules missing or tampered — re-applying"
            "${APPLY_SH}" apply || log "Re-apply failed"
            if ! config_server_running; then
                python3 /opt/strict-browse/enforcer/config_server.py &
            fi
        fi
    elif ! config_server_running; then
        python3 /opt/strict-browse/enforcer/config_server.py &
    fi
    sleep "${INTERVAL}"
done
