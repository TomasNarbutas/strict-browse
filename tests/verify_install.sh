#!/usr/bin/env bash
set -euo pipefail

echo "== strict-browse v2 post-install checks =="

fail() { echo "FAIL: $*" >&2; exit 1; }
pass() { echo "OK: $*"; }

[[ -x /opt/strict-browse/bin/strict-browse-enforcer ]] || fail "enforcer binary missing"
[[ -x /opt/strict-browse/bin/strict-browse-gate ]] || fail "gate binary missing"
[[ -f /etc/systemd/system/strict-browse-enforcer.service ]] || fail "systemd unit missing"
[[ -f "${HOME}/.config/autostart/strict-browse-gate.desktop" ]] || fail "autostart missing"

pass "files installed"

if systemctl is-active --quiet strict-browse-enforcer.service; then
  pass "enforcer daemon active"
else
  fail "enforcer daemon not active"
fi

if [[ -S /run/strict-browse/enforcer.sock ]]; then
  pass "enforcer API socket present"
else
  fail "enforcer API socket missing"
fi

if [[ -e /opt/strict-browse/laptop-profile ]]; then
  listeners="$(ss -H -ltn 'sport = :17543')" || fail "could not check port 17543"
  [[ -z "${listeners}" ]] || fail "unexpected TCP listener on port 17543 in laptop profile"
  pass "YouTube config listener absent in laptop profile"
  config="$(strict-browse status)" || fail "strict-browse status failed"
else
  config="$(curl -sf http://127.0.0.1:17543/config)" || fail "YouTube config listener not responding"
  pass "YouTube config listener responding"
fi
mode="$(echo "${config}" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("mode","free"))')"
if [[ "${mode}" == "strict" ]]; then
  pgrep -f "dnsmasq.*/run/strict-browse/dnsmasq.conf" >/dev/null && pass "dnsmasq running" || fail "dnsmasq not running"
  nft list table inet strict_browse >/dev/null 2>&1 && pass "nftables present" || fail "nftables missing"
else
  pass "free mode — skipping strict enforcement checks"
fi

echo ""
echo "All automated post-install checks passed."
