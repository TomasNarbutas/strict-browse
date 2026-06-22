#!/bin/bash
# Apply or clear strict-browse DNS + firewall rules.
# Invoked as: apply.sh <read|free|strict> [json_payload]
# Must run as root (via sudoers for gate user).

set -euo pipefail

STATE_DIR="/var/lib/strict-browse"
RUN_DIR="/run/strict-browse"
DNSMASQ_DIR="${RUN_DIR}/dnsmasq.d"
CONFIG_FILE="${STATE_DIR}/config.json"
SESSION_FILE="${RUN_DIR}/session.json"
LOCK_FILE="${RUN_DIR}/locked"
RESOLVED_DROPIN="/etc/systemd/resolved.conf.d/strict-browse.conf"
NFT_TABLE="inet strict_browse"
DNSMASQ_PID="${RUN_DIR}/dnsmasq.pid"
DNSMASQ_CONF="${RUN_DIR}/dnsmasq.conf"
UPSTREAM_DNS="${STRICT_BROWSE_UPSTREAM_DNS:-1.1.1.1}"
INSTALL_DIR="/opt/strict-browse"

mkdir -p "${STATE_DIR}" "${RUN_DIR}" "${DNSMASQ_DIR}"
chmod 755 "${STATE_DIR}" "${RUN_DIR}"

default_config() {
    cat <<'EOF'
{"mode":"free","list_type":"whitelist","domains":[]}
EOF
}

read_config() {
    if [[ -f "${CONFIG_FILE}" ]]; then
        cat "${CONFIG_FILE}"
    else
        default_config
    fi
}

write_config() {
    local payload="$1"
    chattr -i "${CONFIG_FILE}" 2>/dev/null || true
    echo "${payload}" > "${CONFIG_FILE}"
    chmod 444 "${CONFIG_FILE}"
    cp "${CONFIG_FILE}" "${SESSION_FILE}"
    chmod 444 "${SESSION_FILE}"
}

lock_session() {
    touch "${LOCK_FILE}"
    chmod 444 "${LOCK_FILE}"
    chattr +i "${CONFIG_FILE}" 2>/dev/null || true
    chmod 700 "${INSTALL_DIR}/enforcer/apply.sh" 2>/dev/null || true
    chmod 700 "${INSTALL_DIR}/enforcer/gate-apply.sh" 2>/dev/null || true
    chmod 700 "${INSTALL_DIR}/enforcer/gate-open.sh" 2>/dev/null || true
    chmod -R a-w "${INSTALL_DIR}" 2>/dev/null || true
    # shellcheck source=session-guard.sh
    source "${INSTALL_DIR}/enforcer/session-guard.sh"
    lock_gate_ui_access
}

unlock_session() {
    rm -f "${LOCK_FILE}"
    chattr -i "${CONFIG_FILE}" 2>/dev/null || true
    chmod 644 "${CONFIG_FILE}" 2>/dev/null || true
    chmod 755 "${INSTALL_DIR}/enforcer/apply.sh" 2>/dev/null || true
    chmod 755 "${INSTALL_DIR}/enforcer/gate-apply.sh" 2>/dev/null || true
    chmod 755 "${INSTALL_DIR}/enforcer/gate-open.sh" 2>/dev/null || true
    chmod -R u+w "${INSTALL_DIR}" 2>/dev/null || true
    if [[ -f "${INSTALL_DIR}/enforcer/session-guard.sh" ]]; then
        # shellcheck source=session-guard.sh
        source "${INSTALL_DIR}/enforcer/session-guard.sh"
        lock_gate_ui_access
    fi
}

require_gate_authorization() {
    local from_gate=0
    for arg in "$@"; do
        if [[ "${arg}" == "--from-gate" ]]; then
            from_gate=1
        fi
    done
    if [[ "${from_gate}" -ne 1 ]]; then
        echo "Mode and site lists can only be changed from the login gate." >&2
        echo "Log out or reboot to change restrictions." >&2
        exit 1
    fi
}

stop_dnsmasq() {
    if [[ -f "${DNSMASQ_PID}" ]]; then
        kill "$(cat "${DNSMASQ_PID}")" 2>/dev/null || true
        rm -f "${DNSMASQ_PID}"
    fi
    pkill -f "dnsmasq.*${DNSMASQ_CONF}" 2>/dev/null || true
}

clear_nftables() {
    nft delete table ${NFT_TABLE} 2>/dev/null || true
}

clear_resolved_override() {
    rm -f "${RESOLVED_DROPIN}" "${RUN_DIR}/resolv.conf"
    ln -sf /run/systemd/resolve/stub-resolv.conf /etc/resolv.conf
    systemctl restart systemd-resolved 2>/dev/null || true
}

clear_rules() {
    stop_dnsmasq
    clear_nftables
    clear_resolved_override
    rm -rf "${DNSMASQ_DIR}"/*
    rm -f "${SESSION_FILE}"
}

generate_dnsmasq_rules() {
    local mode="$1"
    local list_type="$2"
    local domains_json="$3"

    rm -rf "${DNSMASQ_DIR}"/*
    mkdir -p "${DNSMASQ_DIR}"

    cat > "${DNSMASQ_CONF}" <<EOF
listen-address=127.0.0.1
bind-dynamic
port=53
user=root
group=root
no-resolv
no-poll
cache-size=1000
conf-dir=${DNSMASQ_DIR},*.conf
EOF

    if [[ "${mode}" != "strict" ]]; then
        return
    fi

    local rules_file="${DNSMASQ_DIR}/rules.conf"
    : > "${rules_file}"

    if [[ "${list_type}" == "whitelist" ]]; then
        local effective_domains
        effective_domains="$(python3 "${INSTALL_DIR}/enforcer/builtin_allowlist.py" merge-whitelist "${domains_json}")"
        while IFS= read -r domain; do
            [[ -z "${domain}" ]] && continue
            echo "server=/${domain}/${UPSTREAM_DNS}" >> "${rules_file}"
        done < <(echo "${effective_domains}" | python3 -c 'import json,sys; [print(d) for d in json.load(sys.stdin)]')
        echo "address=/#/0.0.0.0" >> "${rules_file}"
    else
        local effective_domains
        effective_domains="$(python3 "${INSTALL_DIR}/enforcer/builtin_allowlist.py" filter-blacklist "${domains_json}")"
        echo "server=/#/${UPSTREAM_DNS}" >> "${rules_file}"
        while IFS= read -r domain; do
            [[ -z "${domain}" ]] && continue
            echo "address=/${domain}/0.0.0.0" >> "${rules_file}"
        done < <(echo "${effective_domains}" | python3 -c 'import json,sys; [print(d) for d in json.load(sys.stdin)]')
    fi
}

apply_nftables() {
    local mode="$1"
    nft delete table ${NFT_TABLE} 2>/dev/null || true
    nft -f - <<EOF
table ${NFT_TABLE} {
    chain output {
        type filter hook output priority 0; policy accept;
        udp dport 53 ip daddr 127.0.0.0/8 accept
        tcp dport 53 ip daddr 127.0.0.0/8 accept
        meta skuid 0 udp dport 53 accept
        meta skuid 0 tcp dport 53 accept
        tcp dport 853 drop
        udp dport 853 drop
        udp dport 53 drop
        tcp dport 53 drop
    }
}
EOF
}

apply_resolved_override() {
    mkdir -p "$(dirname "${RESOLVED_DROPIN}")"
    cat > "${RESOLVED_DROPIN}" <<EOF
[Resolve]
DNS=127.0.0.1
FallbackDNS=
DNSStubListener=no
LLMNR=no
MulticastDNS=no
EOF
    systemctl restart systemd-resolved
    sleep 1

    echo "nameserver 127.0.0.1" > "${RUN_DIR}/resolv.conf"
    ln -sf "${RUN_DIR}/resolv.conf" /etc/resolv.conf

    while read -r link; do
        [[ -n "${link}" ]] || continue
        resolvectl dns "${link}" 127.0.0.1 2>/dev/null || true
        resolvectl domain "${link}" "~." 2>/dev/null || true
    done < <(resolvectl status 2>/dev/null | awk '/^Link [0-9]+ / {print $2}')
    resolvectl flush-caches 2>/dev/null || true
}

start_dnsmasq() {
    stop_dnsmasq
    dnsmasq --conf-file="${DNSMASQ_CONF}" --pid-file="${DNSMASQ_PID}"
    sleep 0.5
    if [[ ! -f "${DNSMASQ_PID}" ]] || ! kill -0 "$(cat "${DNSMASQ_PID}")" 2>/dev/null; then
        echo "dnsmasq failed to start" >&2
        exit 1
    fi
}

apply_strict_from_config() {
    local config
    config="$(read_config)"
    local mode list_type domains_json
    mode="$(echo "${config}" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("mode","free"))')"
    if [[ "${mode}" != "strict" ]]; then
        clear_rules
        return 0
    fi

    list_type="$(echo "${config}" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("list_type","whitelist"))')"
    domains_json="$(echo "${config}" | python3 -c 'import json,sys; print(json.dumps(json.load(sys.stdin).get("domains",[])))')"

    generate_dnsmasq_rules "${mode}" "${list_type}" "${domains_json}"
    apply_resolved_override
    start_dnsmasq
    apply_nftables strict
    cp "${CONFIG_FILE}" "${SESSION_FILE}"
    if [[ -f "${LOCK_FILE}" ]] || python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("mode"))' "${CONFIG_FILE}" | grep -q strict; then
        lock_session
    fi
}

action_read() {
    read_config
}

action_free() {
    require_gate_authorization "$@"
    write_config '{"mode":"free","list_type":"whitelist","domains":[]}'
    clear_rules
    unlock_session
}

action_strict() {
    local payload="$1"
    shift
    require_gate_authorization "$@"
    write_config "${payload}"
    apply_strict_from_config
    lock_session
}

action_apply() {
    apply_strict_from_config
}

require_root() {
    if [[ "${EUID}" -ne 0 ]]; then
        echo "apply.sh must run as root" >&2
        exit 1
    fi
}

main() {
    require_root
    local action="${1:-}"
    case "${action}" in
        read)
            action_read
            ;;
        free)
            shift
            action_free "$@"
            ;;
        strict)
            local payload="${2:?missing json payload}"
            shift 2
            action_strict "${payload}" "$@"
            ;;
        apply)
            action_apply
            ;;
        *)
            echo "usage: $0 <read|free|strict|apply> [json] [--from-gate]" >&2
            exit 1
            ;;
    esac
}

main "$@"
