"""Per-login gate session state."""

from __future__ import annotations

import os
import math
import secrets
import subprocess
import time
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
    if gate_already_used() and not can_open_gate_manually():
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
    """Allow free mode once per login and curation quick-return outside lockdown."""
    from dataclasses import replace
    from strict_browse.common.config import read_config, youtube_whitelist_config
    from strict_browse.common.lockdown import lockdown_state

    if lockdown_state()["active"]:
        return False
    config = read_config()
    curation = youtube_whitelist_config()
    if (config == replace(curation, domains=config.domains)
            and set(config.domains) == set(curation.domains)):
        return True
    return config.mode == "free" and not gate_already_used()


def open_gate(force: bool = False) -> str:
    if not force:
        require_gate_available()
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    token = secrets.token_hex(24)
    if force:
        # Scoped token: only lockdown apply/release accept it, so the
        # any-mode lockdown shortcut can never loosen the current mode.
        token += ":lockdown"
    consume_token()
    token_created_at = TOKEN_FILE.with_name("token_created_at")
    for path, text in ((token_created_at, str(time.monotonic())), (TOKEN_FILE, token)):
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
            stream.write(text)
    return token


def relaxation_remaining() -> int:
    """Seconds left on this token's monotonic, enforcer-owned deadline."""
    token_created_at = TOKEN_FILE.with_name("token_created_at")
    try:
        created = float(token_created_at.read_text())
    except (OSError, ValueError) as exc:
        raise GateError("Gate timestamp unavailable; reopen the gate.") from exc
    if not math.isfinite(created):
        raise GateError("Invalid gate timestamp; reopen the gate.")
    return max(0, min(60, math.ceil(created + 60 - time.monotonic())))


def token_is_lockdown_scoped(token: str) -> bool:
    return token.endswith(":lockdown")


def validate_token(token: str) -> None:
    if not TOKEN_FILE.is_file():
        raise GateError("Gate session is not open.")
    expected = TOKEN_FILE.read_text().strip()
    if not token or token != expected:
        raise GateError("Invalid gate session token.")


def consume_token() -> None:
    TOKEN_FILE.unlink(missing_ok=True)
    TOKEN_FILE.with_name("token_created_at").unlink(missing_ok=True)
