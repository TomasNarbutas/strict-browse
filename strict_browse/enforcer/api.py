"""Unix socket API for the login gate."""

from __future__ import annotations

import json
import os
import socket
import threading
from typing import Any

from strict_browse.common.config import BrowseConfig, read_config
from strict_browse.common.paths import RUN_DIR, SOCKET_FILE
from strict_browse.enforcer import apply_engine
from strict_browse.enforcer.session import (
    GateError,
    consume_token,
    open_gate,
    validate_token,
)


class EnforcerAPI:
    def handle(self, request: dict[str, Any]) -> dict[str, Any]:
        cmd = request.get("cmd", "")
        try:
            if cmd == "status":
                config = read_config()
                return {"ok": True, "config": config.to_dict()}
            if cmd == "open_gate":
                token = open_gate()
                return {"ok": True, "token": token}
            if cmd == "can_open_gate":
                from strict_browse.enforcer.session import can_open_gate_manually

                return {"ok": True, "allowed": can_open_gate_manually()}
            if cmd == "read_config":
                token = request.get("token", "")
                validate_token(token)
                return {"ok": True, "config": read_config().to_dict()}
            if cmd == "apply_free":
                validate_token(request.get("token", ""))
                apply_engine.apply_free()
                consume_token()
                return {"ok": True, "config": BrowseConfig().to_dict()}
            if cmd == "apply_strict":
                validate_token(request.get("token", ""))
                payload = request.get("config", {})
                config = BrowseConfig.from_dict(payload)
                config.mode = "strict"
                apply_engine.apply_strict(config)
                consume_token()
                return {"ok": True, "config": config.to_dict()}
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


def request(cmd: str, *, token: str | None = None, config: dict | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {"cmd": cmd}
    if token is not None:
        payload["token"] = token
    if config is not None:
        payload["config"] = config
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
