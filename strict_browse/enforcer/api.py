"""Unix socket API for the login gate."""

from __future__ import annotations

import json
import os
import socket
import threading
from datetime import datetime
from typing import Any

from strict_browse.common.config import (
    BrowseConfig,
    read_config,
    simple_block_config,
    youtube_whitelist_config,
)
from strict_browse.common.lockdown import lockdown_state, write_lockdown
from strict_browse.common.paths import RUN_DIR, SOCKET_FILE, is_laptop_profile
from strict_browse.common.youtube_allowlist import (
    allowlist_revision, load_allowlist, save_allowlist, validate_video_id,
)
from strict_browse.enforcer import apply_engine
from strict_browse.enforcer.session import (
    GateError,
    clear_gate_used,
    consume_token,
    open_gate,
    mark_gate_used,
    relaxation_remaining,
    token_is_lockdown_scoped,
    validate_token,
)


_REQUEST_LOCK = threading.Lock()


def _is_benchmark(config: BrowseConfig) -> bool:
    """Simple Block and Youtube-whitelist are the restriction benchmarks.

    They are always enterable immediately from any mode: Simple is the
    baseline everything else is measured against, and curation only ever
    narrows (no browser navigation, no playback). Exact preset match only.
    """
    for preset in (simple_block_config(), youtube_whitelist_config()):
        if (config.mode == preset.mode
                and config.list_type == preset.list_type
                and set(config.domains) == set(preset.domains)
                and config.youtube_protection == preset.youtube_protection
                and config.family_dns == preset.family_dns
                and config.youtube_playback == preset.youtube_playback
                and config.youtube_curation == preset.youtube_curation):
            return True
    return False


def _enters_benchmark_cleanly(previous: BrowseConfig, requested: BrowseConfig) -> bool:
    """True when switching to a benchmark preset drops no custom blocks.

    Entering Simple Block or Youtube-whitelist is immediate (they are the
    reference points), but smuggling a custom-added domain removal inside a
    preset switch still waits.
    """
    if previous.list_type != "blacklist" or requested.list_type != "blacklist":
        return False
    before = set(previous.domains)
    if requested.youtube_curation:
        # Curation blocks all browser navigation, replacing this marker.
        before.discard("youtube.com")
    return not (before - set(requested.domains))


def requires_relaxation(previous: BrowseConfig, requested: BrowseConfig) -> bool:
    """Detect removed blocks, added allowances and less restrictive modes."""
    if requested.mode == "free":
        return True
    if _is_benchmark(requested) and _enters_benchmark_cleanly(previous, requested):
        return False
    if (previous.youtube_protection and not requested.youtube_protection
            or previous.family_dns and not requested.family_dns):
        return True
    if previous.youtube_curation and not requested.youtube_curation:
        return True
    if not previous.youtube_playback and requested.youtube_playback:
        return True
    if previous.mode == "free":
        return False
    before, after = set(previous.domains), set(requested.domains)
    if requested.youtube_curation and previous.list_type == "blacklist":
        # Curation blocks all browser navigation, replacing this navigation-only marker.
        before.discard("youtube.com")
    if previous.list_type == requested.list_type:
        return bool(before - after) if requested.list_type == "blacklist" else bool(after - before)
    if previous.list_type == "whitelist":
        return True
    from strict_browse.common.allowlist import host_matches_entry

    return any(host_matches_entry(allowed, blocked) or host_matches_entry(blocked, allowed)
               for allowed in after for blocked in before)


class EnforcerAPI:
    def handle(self, request: dict[str, Any]) -> dict[str, Any]:
        # Each socket gets its own API instance: the lock must be shared.
        with _REQUEST_LOCK:
            return self._handle(request)

    def _handle(self, request: dict[str, Any]) -> dict[str, Any]:
        cmd = request.get("cmd", "")
        try:
            if cmd == "status":
                config = read_config()
                return {"ok": True, "config": config.to_dict()}
            if cmd == "open_gate":
                token = open_gate()
                return {"ok": True, "token": token}
            if cmd == "open_lockdown_gate":
                token = open_gate(force=True)
                return {"ok": True, "token": token}
            if cmd == "can_open_gate":
                from strict_browse.enforcer.session import can_open_gate_manually

                return {"ok": True, "allowed": can_open_gate_manually()}
            if cmd == "read_config":
                token = request.get("token", "")
                validate_token(token)
                return {"ok": True, "config": read_config().to_dict()}
            if cmd in {"list_youtube_whitelist", "remove_youtube_whitelist"}:
                if is_laptop_profile():
                    return {"ok": False, "error": "YouTube whitelist is unavailable on the laptop profile"}
                token = request.get("token", "")
                validate_token(token)
                if token_is_lockdown_scoped(token):
                    return {"ok": False, "error": "lockdown shortcut cannot manage YouTube whitelist"}
                if lockdown_state()["active"]:
                    return {"ok": False, "error": "lockdown is active"}
                if cmd == "list_youtube_whitelist":
                    return {"ok": True, "videos": [
                        {"video_id": video_id, "title": record["title"], "url": record["url"]}
                        for video_id, record in load_allowlist().items()
                    ]}
                payload = request.get("config", {})
                if not isinstance(payload, dict):
                    return {"ok": False, "error": "Expected config object"}
                video_id = payload.get("video_id", payload.get("videoId", request.get("videoId")))
                if not isinstance(video_id, str):
                    return {"ok": False, "error": "Expected videoId string"}
                validate_video_id(video_id)
                records = load_allowlist()
                records.pop(video_id, None)
                save_allowlist(records)
                revision = allowlist_revision(records)
                return {"ok": True, "revision": revision,
                        "youtube_allowlist_revision": revision, "youtube_allowlisted_count": len(records)}
            if cmd == "apply_free":
                token = request.get("token", "")
                validate_token(token)
                if token_is_lockdown_scoped(token):
                    return {"ok": False, "error": "lockdown shortcut cannot change mode"}
                if lockdown_state()["active"]:
                    return {"ok": False, "error": "lockdown is active"}
                remaining = relaxation_remaining()
                if remaining:
                    return {"ok": False, "error": f"retry_after:{remaining}"}
                apply_engine.apply_free()
                mark_gate_used()
                consume_token()
                return {"ok": True, "config": BrowseConfig().to_dict()}
            if cmd == "apply_strict":
                token = request.get("token", "")
                validate_token(token)
                if token_is_lockdown_scoped(token):
                    return {"ok": False, "error": "lockdown shortcut cannot change mode"}
                if lockdown_state()["active"]:
                    return {"ok": False, "error": "lockdown is active"}
                payload = request.get("config", {})
                config = BrowseConfig.from_dict(payload)
                config.mode = "strict"
                if config.youtube_curation and is_laptop_profile():
                    return {"ok": False, "error": "YouTube whitelist is unavailable on the laptop profile"}
                if config.list_type not in {"blacklist", "whitelist"}:
                    return {"ok": False, "error": "invalid list type"}
                if requires_relaxation(read_config(), config):
                    remaining = relaxation_remaining()
                    if remaining:
                        return {"ok": False, "error": f"retry_after:{remaining}"}
                apply_engine.apply_strict(config)
                consume_token()
                return {"ok": True, "config": config.to_dict()}
            if cmd == "get_lockdown":
                return {"ok": True, **lockdown_state()}
            if cmd == "apply_lockdown":
                validate_token(request.get("token", ""))
                if lockdown_state()["active"]:
                    return {"ok": False, "error": "lockdown is already active"}
                try:
                    until = datetime.fromisoformat(request.get("until", ""))
                except ValueError:
                    return {"ok": False, "error": "invalid datetime"}
                if until <= datetime.now():
                    return {"ok": False, "error": "lockdown time must be in the future"}
                write_lockdown(until)
                apply_engine.apply_strict(BrowseConfig(mode="strict", list_type="whitelist", domains=[]))
                return {"ok": True, "until": until.isoformat()}
            if cmd == "release_lockdown":
                validate_token(request.get("token", ""))
                state = lockdown_state()
                if state["active"]:
                    return {"ok": False, "error": "lockdown is still active"}
                clear_gate_used()
                return {"ok": True}
            if cmd == "reapply":
                apply_engine.apply_from_config(lock=read_config().mode == "strict")
                return {"ok": True}
            return {"ok": False, "error": f"unknown command: {cmd}"}
        except GateError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}


def _handle_client(conn: socket.socket) -> None:
    api = EnforcerAPI()
    try:
        data = b""
        while True:
            chunk = conn.recv(4096)
            if not chunk:
                break
            data += chunk
            if b"\n" in data:
                break
        if not data:
            return
        request = json.loads(data.decode().strip())
        response = api.handle(request)
        conn.sendall((json.dumps(response) + "\n").encode())
    except (json.JSONDecodeError, OSError):
        pass
    finally:
        conn.close()


def serve_api() -> None:
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    if SOCKET_FILE.exists():
        SOCKET_FILE.unlink()
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(SOCKET_FILE))
    os.chmod(SOCKET_FILE, 0o666)
    server.listen(5)
    while True:
        conn, _ = server.accept()
        threading.Thread(target=_handle_client, args=(conn,), daemon=True).start()


def request(cmd: str, *, token: str | None = None, config: dict | None = None, until: str | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {"cmd": cmd}
    if token is not None:
        payload["token"] = token
    if config is not None:
        payload["config"] = config
    if until is not None:
        payload["until"] = until
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.connect(str(SOCKET_FILE))
    client.sendall((json.dumps(payload) + "\n").encode())
    data = b""
    while b"\n" not in data:
        chunk = client.recv(4096)
        if not chunk:
            break
        data += chunk
    client.close()
    return json.loads(data.decode().strip())
