"""Read/write strict-browse configuration via privileged gate helpers."""

from __future__ import annotations

import json
import os
import subprocess
from typing import Any

GATE_OPEN = "/opt/strict-browse/enforcer/gate-open.sh"
GATE_APPLY = "/opt/strict-browse/enforcer/gate-apply.sh"
AUTOSTART_FILE = os.path.expanduser("~/.config/autostart/strict-browse-gate.desktop")


class GateSession:
    def __init__(self) -> None:
        self.token = self._open()

    def _open(self) -> str:
        cmd = ["sudo", GATE_OPEN]
        if os.path.isfile(AUTOSTART_FILE):
            cmd.append(AUTOSTART_FILE)
        result = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if result.returncode != 0:
            detail = result.stderr.strip() or result.stdout.strip() or "could not open gate session"
            raise RuntimeError(detail)
        token = result.stdout.strip()
        if not token:
            raise RuntimeError("Gate session returned no token")
        return token

    def _run(self, action: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        cmd = ["sudo", GATE_APPLY, self.token, action]
        if payload is not None:
            cmd.append(json.dumps(payload))
        result = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if result.returncode != 0:
            detail = result.stderr.strip() or result.stdout.strip() or "unknown error"
            raise RuntimeError(detail)
        if result.stdout.strip():
            return json.loads(result.stdout)
        return {}


_session: GateSession | None = None


def get_session() -> GateSession:
    global _session
    if _session is None:
        _session = GateSession()
    return _session


def load_saved_config() -> dict[str, Any] | None:
    try:
        return get_session()._run("read")
    except (RuntimeError, json.JSONDecodeError, FileNotFoundError):
        return None


def apply_free_mode() -> None:
    get_session()._run("free")


def apply_strict_mode(list_type: str, domains: list[str]) -> None:
    get_session()._run(
        "strict",
        {
            "mode": "strict",
            "list_type": list_type,
            "domains": domains,
        },
    )
