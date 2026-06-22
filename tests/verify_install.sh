#!/usr/bin/env bash
# Post-install verification (run after: sudo ./install.sh)
set -euo pipefail

echo "== strict-browse post-install checks =="

fail() { echo "FAIL: $*" >&2; exit 1; }
pass() { echo "OK: $*"; }

[[ -x /opt/strict-browse/enforcer/apply.sh ]] || fail "apply.sh not installed"
[[ -f /etc/systemd/system/strict-browse-enforcer.service ]] || fail "systemd unit missing"
[[ -f "${HOME}/.config/autostart/strict-browse-gate.desktop" ]] || fail "autostart desktop entry missing"

pass "files installed"

config="$(sudo /opt/strict-browse/enforcer/apply.sh read)"
echo "${config}" | python3 -c 'import json,sys; json.load(sys.stdin)' || fail "config.json invalid"
pass "config readable"

mode="$(echo "${config}" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("mode","free"))')"

if curl -sf http://127.0.0.1:17543/config >/dev/null; then
    pass "config server responding"
else
    fail "config server not responding on :17543"
fi

if systemctl is-active --quiet strict-browse-enforcer.service; then
    pass "enforcer service active"
else
    fail "enforcer service not active"
fi

if [[ "${mode}" == "strict" ]]; then
    pgrep -f "dnsmasq.*/run/strict-browse/dnsmasq.conf" >/dev/null && pass "dnsmasq running" || fail "dnsmasq not running in strict mode"
    nft list table inet strict_browse >/dev/null 2>&1 && pass "nftables rules present" || fail "nftables table missing"
else
    pass "free mode — skipping dnsmasq/nftables strict checks"
fi

echo ""
echo "All automated post-install checks passed."
echo "Manual: log out/in to verify gate UI; test whitelist/blacklist browsing."
