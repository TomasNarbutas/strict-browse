"""Apply or clear DNS + firewall enforcement rules."""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path

from strict_browse.common.allowlist import effective_allowlist, effective_blacklist, expand_domain_companions
from strict_browse.common.config import ALWAYS_BLOCK_DOMAINS, BrowseConfig, read_config, unlock_config, write_config
from strict_browse.common.paths import (
    DNSMASQ_CONF,
    DNSMASQ_DIR,
    DNSMASQ_PID,
    LOCK_FILE,
    NFT_TABLE,
    PAUSE_FILE,
    RESOLVED_DROPIN,
    RESOLV_OVERRIDE,
    RUN_DIR,
    SESSION_FILE,
    STATE_DIR,
    UPSTREAM_DNS,
    UPSTREAM_DNS_SECONDARY,
)
from strict_browse.enforcer.firefox_policy import write_firefox_policies
from strict_browse.enforcer.session import clear_gate_used, mark_gate_used

ETC_RESOLV = Path("/etc/resolv.conf")
RESOLVED_STUB = Path("/run/systemd/resolve/stub-resolv.conf")
RESOLVED_UPSTREAM = Path("/run/systemd/resolve/resolv.conf")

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


def _owns_resolver() -> bool:
    return ETC_RESOLV.is_symlink() and Path(os.readlink(ETC_RESOLV)) == RESOLV_OVERRIDE


def _copy_resolver(source: Path, destination: Path) -> None:
    info = source.lstat()
    shutil.copy2(source, destination, follow_symlinks=False)
    os.chown(destination, info.st_uid, info.st_gid, follow_symlinks=False)


def _save_resolver() -> None:
    # An already-owned link without a backup denotes a legacy installation.
    backup = STATE_DIR / "resolver-original"
    if _owns_resolver() or backup.is_dir():
        return
    with tempfile.TemporaryDirectory(dir=STATE_DIR) as temporary:
        snapshot = Path(temporary) / "snapshot"
        snapshot.mkdir(mode=0o700)
        if ETC_RESOLV.is_symlink() or ETC_RESOLV.is_file():
            _copy_resolver(ETC_RESOLV, snapshot / "resolv.conf")
        elif ETC_RESOLV.exists():
            raise RuntimeError(f"Unsupported resolver file: {ETC_RESOLV}")
        snapshot.rename(backup)


def _replace_resolver(*, source: Path | None = None, target: Path | None = None) -> None:
    with tempfile.TemporaryDirectory(dir=ETC_RESOLV.parent) as temporary:
        replacement = Path(temporary) / "resolv.conf"
        if source is not None:
            _copy_resolver(source, replacement)
        else:
            replacement.symlink_to(target)
        replacement.replace(ETC_RESOLV)


def clear_resolved_override() -> None:
    backup = STATE_DIR / "resolver-original"
    original = backup / "resolv.conf"
    had_dropin = RESOLVED_DROPIN.exists() or RESOLVED_DROPIN.is_symlink()
    RESOLVED_DROPIN.unlink(missing_ok=True)
    if had_dropin or _owns_resolver() or backup.is_dir():
        _run(["systemctl", "restart", "systemd-resolved"])
    if _owns_resolver():
        if original.is_symlink() and not (ETC_RESOLV.parent / os.readlink(original)).is_file():
            raise RuntimeError(f"Original resolver target is unavailable: {os.readlink(original)}")
        if original.is_symlink() or original.is_file():
            _replace_resolver(source=original)
        elif backup.is_dir():
            ETC_RESOLV.unlink()
        else:
            # Legacy installs did not save the original resolver.
            fallback = next((p for p in (RESOLVED_STUB, RESOLVED_UPSTREAM) if p.is_file()), None)
            if fallback is None:
                raise RuntimeError("Cannot restore legacy resolver: no systemd-resolved resolver file")
            _replace_resolver(target=fallback)
    RESOLV_OVERRIDE.unlink(missing_ok=True)
    if backup.is_dir():
        shutil.rmtree(backup)


def clear_rules() -> None:
    stop_dnsmasq()
    clear_nftables()
    clear_resolved_override()
    for child in DNSMASQ_DIR.glob("*"):
        child.unlink(missing_ok=True)
    SESSION_FILE.unlink(missing_ok=True)


def teardown() -> None:
    """Uninstall enforcement, failing if any owned network state remains."""
    clear_resolved_override()
    # Match the project config rather than trusting a potentially stale PID.
    pattern = rf"(^|/)dnsmasq .*--conf-file={DNSMASQ_CONF}( |$)"
    result = _run(["pkill", "-TERM", "-f", pattern], check=False)
    if result.returncode not in (0, 1):
        raise RuntimeError(f"Could not stop Strict Browse dnsmasq: {result.stderr}")
    for _ in range(50):
        result = _run(["pgrep", "-f", pattern], check=False)
        if result.returncode == 1:
            break
        if result.returncode != 0:
            raise RuntimeError(f"Could not check Strict Browse dnsmasq: {result.stderr}")
        time.sleep(0.1)
    else:
        raise RuntimeError("Strict Browse dnsmasq is still running")
    tables = _run(["nft", "list", "tables"]).stdout.splitlines()
    if any(line.split() == ["table", *NFT_TABLE.split()] for line in tables):
        _run(["nft", "delete", "table", *NFT_TABLE.split()])


def is_paused() -> bool:
    return PAUSE_FILE.is_file()


def pause() -> None:
    """Session pause: tear down all enforcement until reboot or unpause.

    The flag lives in tmpfs, so a reboot always resumes normal enforcement.
    Saved config is untouched, so unpause restores the previous mode.
    """
    ensure_dirs()
    PAUSE_FILE.touch()
    PAUSE_FILE.chmod(0o644)
    stop_dnsmasq()
    clear_nftables()
    clear_resolved_override()
    write_firefox_policies(read_config())


def unpause() -> None:
    PAUSE_FILE.unlink(missing_ok=True)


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

    rules_file = DNSMASQ_DIR / "rules.conf"
    lines: list[str] = []
    if config.mode != "strict":
        lines.append(f"server=/#/{UPSTREAM_DNS}")
        lines.append(f"server=/#/{UPSTREAM_DNS_SECONDARY}")
        blocked = expand_domain_companions(list(ALWAYS_BLOCK_DOMAINS))
    elif config.list_type == "whitelist":
        for domain in effective_allowlist(config.domains):
            lines.append(f"server=/{domain}/{UPSTREAM_DNS}")
            lines.append(f"server=/{domain}/{UPSTREAM_DNS_SECONDARY}")
        lines.append("address=/#/0.0.0.0")
        lines.append("address=/#/::")
        blocked = effective_blacklist([])
    else:
        lines.append(f"server=/#/{UPSTREAM_DNS}")
        lines.append(f"server=/#/{UPSTREAM_DNS_SECONDARY}")
        blocked = effective_blacklist(config.domains)
    for domain in blocked:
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
    _save_resolver()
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
    if not _owns_resolver():
        _replace_resolver(target=RESOLV_OVERRIDE)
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
    generate_dnsmasq_rules(config)
    apply_resolved_override()
    start_dnsmasq()
    apply_nftables()
    write_firefox_policies(config)
    if config.mode != "strict":
        if not lock:
            unlock_enforcement()
    else:
        write_config(config, lock=lock)
        if lock:
            lock_enforcement()


def apply_free() -> None:
    ensure_dirs()
    config = BrowseConfig()
    generate_dnsmasq_rules(config)
    apply_resolved_override()
    start_dnsmasq()
    apply_nftables()
    write_firefox_policies(config)
    write_config(config, lock=False)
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
