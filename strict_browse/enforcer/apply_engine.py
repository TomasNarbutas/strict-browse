"""Apply or clear DNS + firewall enforcement rules."""

from __future__ import annotations

import os
import signal
import subprocess
import time
from pathlib import Path

from strict_browse.common.allowlist import effective_allowlist, effective_blacklist
from strict_browse.common.config import BrowseConfig, read_config, unlock_config, write_config
from strict_browse.common.paths import (
    DNSMASQ_CONF,
    DNSMASQ_DIR,
    DNSMASQ_PID,
    LOCK_FILE,
    NFT_TABLE,
    RESOLVED_DROPIN,
    RESOLV_OVERRIDE,
    RUN_DIR,
    SESSION_FILE,
    STATE_DIR,
    UPSTREAM_DNS,
)
from strict_browse.enforcer.session import clear_gate_used, mark_gate_used


def _run(cmd: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, check=check, capture_output=True, text=True)


def ensure_dirs() -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    DNSMASQ_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(STATE_DIR, 0o755)
    os.chmod(RUN_DIR, 0o755)


def stop_dnsmasq() -> None:
    if DNSMASQ_PID.is_file():
        try:
            pid = int(DNSMASQ_PID.read_text().strip())
            os.kill(pid, signal.SIGTERM)
        except (OSError, ValueError):
            pass
        DNSMASQ_PID.unlink(missing_ok=True)
    subprocess.run(["pkill", "-f", f"dnsmasq.*{DNSMASQ_CONF}"], check=False, capture_output=True)


def clear_nftables() -> None:
    subprocess.run(["nft", "delete", "table", NFT_TABLE], check=False, capture_output=True)


def clear_resolved_override() -> None:
    RESOLVED_DROPIN.unlink(missing_ok=True)
    RESOLV_OVERRIDE.unlink(missing_ok=True)
    stub = Path("/run/systemd/resolve/stub-resolv.conf")
    etc_resolv = Path("/etc/resolv.conf")
    if stub.is_file():
        if etc_resolv.is_symlink() or etc_resolv.is_file():
            etc_resolv.unlink(missing_ok=True)
        etc_resolv.symlink_to(stub)
    subprocess.run(["systemctl", "restart", "systemd-resolved"], check=False, capture_output=True)


def clear_rules() -> None:
    stop_dnsmasq()
    clear_nftables()
    clear_resolved_override()
    for child in DNSMASQ_DIR.glob("*"):
        child.unlink(missing_ok=True)
    SESSION_FILE.unlink(missing_ok=True)


def _write_dnsmasq_main() -> None:
    DNSMASQ_CONF.write_text(
        f"""listen-address=127.0.0.1
bind-dynamic
port=53
user=root
group=root
no-resolv
no-poll
cache-size=1000
conf-dir={DNSMASQ_DIR},*.conf
"""
    )


def generate_dnsmasq_rules(config: BrowseConfig) -> None:
    for child in DNSMASQ_DIR.glob("*"):
        child.unlink(missing_ok=True)
    _write_dnsmasq_main()
    if config.mode != "strict":
        return

    rules_file = DNSMASQ_DIR / "rules.conf"
    lines: list[str] = []
    if config.list_type == "whitelist":
        for domain in effective_allowlist(config.domains):
            lines.append(f"server=/{domain}/{UPSTREAM_DNS}")
        lines.append("address=/#/0.0.0.0")
        lines.append("address=/#/::")
    else:
        lines.append(f"server=/#/{UPSTREAM_DNS}")
        for domain in effective_blacklist(config.domains):
            lines.append(f"address=/{domain}/0.0.0.0")
            lines.append(f"address=/{domain}/::")
    rules_file.write_text("\n".join(lines) + "\n")


def apply_nftables() -> None:
    clear_nftables()
    nft_script = f"""
table {NFT_TABLE} {{
    chain output {{
        type filter hook output priority 0; policy accept;
        udp dport 53 ip daddr 127.0.0.0/8 accept
        tcp dport 53 ip daddr 127.0.0.0/8 accept
        meta skuid 0 udp dport 53 accept
        meta skuid 0 tcp dport 53 accept
        tcp dport 853 drop
        udp dport 853 drop
        udp dport 53 drop
        tcp dport 53 drop
    }}
}}
"""
    subprocess.run(["nft", "-f", "-"], input=nft_script, text=True, check=True, capture_output=True)


def apply_resolved_override() -> None:
    RESOLVED_DROPIN.parent.mkdir(parents=True, exist_ok=True)
    RESOLVED_DROPIN.write_text(
        """[Resolve]
DNS=127.0.0.1
FallbackDNS=
DNSStubListener=no
LLMNR=no
MulticastDNS=no
"""
    )
    subprocess.run(["systemctl", "restart", "systemd-resolved"], check=False, capture_output=True)
    time.sleep(1)
    RESOLV_OVERRIDE.write_text("nameserver 127.0.0.1\n")
    etc_resolv = Path("/etc/resolv.conf")
    etc_resolv.unlink(missing_ok=True)
    etc_resolv.symlink_to(RESOLV_OVERRIDE)
    try:
        result = subprocess.run(
            ["resolvectl", "status"],
            capture_output=True,
            text=True,
            check=False,
        )
        for line in result.stdout.splitlines():
            if line.startswith("Link ") and len(line.split()) >= 2:
                link = line.split()[1]
                subprocess.run(["resolvectl", "dns", link, "127.0.0.1"], check=False, capture_output=True)
                subprocess.run(["resolvectl", "domain", link, "~."], check=False, capture_output=True)
        subprocess.run(["resolvectl", "flush-caches"], check=False, capture_output=True)
    except OSError:
        pass


def start_dnsmasq() -> None:
    stop_dnsmasq()
    _run(["dnsmasq", f"--conf-file={DNSMASQ_CONF}", f"--pid-file={DNSMASQ_PID}"])
    time.sleep(0.5)
    if not DNSMASQ_PID.is_file():
        raise RuntimeError("dnsmasq failed to start")
    pid = int(DNSMASQ_PID.read_text().strip())
    os.kill(pid, 0)


def lock_enforcement() -> None:
    LOCK_FILE.touch()
    LOCK_FILE.chmod(0o444)


def unlock_enforcement() -> None:
    LOCK_FILE.unlink(missing_ok=True)
    unlock_config()


def apply_from_config(*, lock: bool = False) -> None:
    ensure_dirs()
    config = read_config()
    if config.mode != "strict":
        clear_rules()
        if not lock:
            unlock_enforcement()
        return
    generate_dnsmasq_rules(config)
    apply_resolved_override()
    start_dnsmasq()
    apply_nftables()
    write_config(config, lock=lock)
    if lock:
        lock_enforcement()


def apply_free() -> None:
    ensure_dirs()
    write_config(BrowseConfig(), lock=False)
    clear_rules()
    unlock_enforcement()
    clear_gate_used()


def apply_strict(config: BrowseConfig) -> None:
    ensure_dirs()
    config.mode = "strict"
    write_config(config, lock=False)
    apply_from_config(lock=True)
    mark_gate_used()


def dnsmasq_running() -> bool:
    return subprocess.run(
        ["pgrep", "-f", f"dnsmasq.*{DNSMASQ_CONF}"],
        capture_output=True,
        check=False,
    ).returncode == 0


def nftables_present() -> bool:
    return subprocess.run(
        ["nft", "list", "table", NFT_TABLE],
        capture_output=True,
        check=False,
    ).returncode == 0
