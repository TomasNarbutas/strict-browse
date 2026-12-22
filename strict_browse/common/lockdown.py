"""Persistent lockdown-until state, survives reboots."""

from __future__ import annotations

import json
from datetime import datetime

from strict_browse.common.paths import LOCKDOWN_FILE


def write_lockdown(until: datetime) -> None:
    LOCKDOWN_FILE.parent.mkdir(parents=True, exist_ok=True)
    LOCKDOWN_FILE.write_text(json.dumps({"until": until.isoformat()}))
    LOCKDOWN_FILE.chmod(0o444)


def clear_lockdown() -> None:
    if LOCKDOWN_FILE.is_file():
        try:
            LOCKDOWN_FILE.chmod(0o644)
        except OSError:
            pass
        LOCKDOWN_FILE.unlink(missing_ok=True)


def lockdown_state() -> dict:
    """Active lockdown info; expired lockdowns are cleared automatically."""
    if not LOCKDOWN_FILE.is_file():
        return {"active": False}
    try:
        data = json.loads(LOCKDOWN_FILE.read_text())
        until = datetime.fromisoformat(data["until"])
    except (json.JSONDecodeError, KeyError, ValueError, OSError):
        return {"active": False}
    remaining = (until - datetime.now()).total_seconds()
    if remaining <= 0:
        clear_lockdown()
        return {"active": False}
    return {"active": True, "until": until.isoformat(), "remaining": int(remaining)}
