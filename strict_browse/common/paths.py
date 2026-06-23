"""Filesystem paths used across strict-browse."""

from __future__ import annotations

from pathlib import Path

INSTALL_DIR = Path("/opt/strict-browse")
STATE_DIR = Path("/var/lib/strict-browse")
RUN_DIR = Path("/run/strict-browse")
CONFIG_FILE = STATE_DIR / "config.json"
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
UPSTREAM_DNS = "1.1.1.1"
NFT_TABLE = "inet strict_browse"
EXTENSION_PORT = 17543
