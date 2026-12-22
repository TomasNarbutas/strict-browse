"""Filesystem paths used across strict-browse."""

from __future__ import annotations

from pathlib import Path

INSTALL_DIR = Path("/opt/strict-browse")
STATE_DIR = Path("/var/lib/strict-browse")
RUN_DIR = Path("/run/strict-browse")
CONFIG_FILE = STATE_DIR / "config.json"
EXTENSION_URL_FILE = STATE_DIR / "extension_xpi_url"
YOUTUBE_ALLOWLIST_FILE = RUN_DIR / "youtube_allowlist.json"
PAUSE_FILE = RUN_DIR / "paused"
LOCKDOWN_FILE = STATE_DIR / "lockdown.json"
SESSION_FILE = RUN_DIR / "session.json"
LOCK_FILE = RUN_DIR / "locked"
SOCKET_FILE = RUN_DIR / "enforcer.sock"
TOKEN_FILE = RUN_DIR / "gate.token"
DNSMASQ_DIR = RUN_DIR / "dnsmasq.d"
DNSMASQ_CONF = RUN_DIR / "dnsmasq.conf"
DNSMASQ_PID = RUN_DIR / "dnsmasq.pid"
RESOLVED_DROPIN = Path("/etc/systemd/resolved.conf.d/strict-browse.conf")
RESOLV_OVERRIDE = RUN_DIR / "resolv.conf"
FOLDERS_FILE = Path.home() / ".config" / "strict-browse" / "folders.json"
UPSTREAM_DNS = "1.1.1.3"
UPSTREAM_DNS_SECONDARY = "1.0.0.3"
NFT_TABLE = "inet strict_browse"
EXTENSION_PORT = 17543
EXTENSION_XPI = INSTALL_DIR / "strict-browse.xpi"


def is_laptop_profile() -> bool:
    """Return whether the installer selected the laptop profile."""
    return (INSTALL_DIR / "laptop-profile").exists()
