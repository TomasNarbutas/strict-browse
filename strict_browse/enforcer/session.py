"""Per-login gate session state."""

from __future__ import annotations

import os
import secrets
import subprocess
from pathlib import Path

from strict_browse.common.paths import RUN_DIR, TOKEN_FILE


class GateError(Exception):
    pass


def _session_id() -> str:
    if os.environ.get("XDG_SESSION_ID"):
        return os.environ["XDG_SESSION_ID"]
    user = os.environ.get("USER", "root")
    try:
        result = subprocess.run(
            ["loginctl", "list-sessions", "--no-legend"],
            capture_output=True,
            text=True,
            check=False,
        )
        for line in result.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 3 and parts[2] == user:
                return parts[0]
    except OSError:
        pass
    return "unknown"


def gate_used_marker() -> Path:
    return RUN_DIR / f"gate-used-{_session_id()}"


def gate_already_used() -> bool:
    return gate_used_marker().is_file()


def mark_gate_used() -> None:
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    marker = gate_used_marker()
    marker.touch()
    marker.chmod(0o444)


def require_gate_available() -> None:
    if gate_already_used():
        raise GateError(
            "Restrictions can only be changed once per login session.\n"
            "Log out or reboot to open the gate again."
        )


def clear_gate_used() -> None:
    marker = gate_used_marker()
    if marker.is_file():
        try:
            marker.chmod(0o644)
        except OSError:
            pass
        marker.unlink(missing_ok=True)


def can_open_gate_manually() -> bool:
    """True when the desktop shortcut may launch the gate (free mode, not locked this session)."""
    if gate_already_used():
        return False
    from strict_browse.common.config import read_config

    return read_config().mode == "free"


def open_gate() -> str:
    require_gate_available()
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    token = secrets.token_hex(24)
    TOKEN_FILE.write_text(token)
    TOKEN_FILE.chmod(0o600)
    return token


def validate_token(token: str) -> None:
    if not TOKEN_FILE.is_file():
        raise GateError("Gate session is not open.")
    expected = TOKEN_FILE.read_text().strip()
    if not token or token != expected:
        raise GateError("Invalid gate session token.")


def consume_token() -> None:
    TOKEN_FILE.unlink(missing_ok=True)
