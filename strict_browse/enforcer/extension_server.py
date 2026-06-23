"""HTTP server for the Firefox companion extension."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

from strict_browse.common.allowlist import is_domain_allowed
from strict_browse.common.config import BrowseConfig, read_config
from strict_browse.common.paths import EXTENSION_PORT, SESSION_FILE


def _load_session_config() -> BrowseConfig:
    if SESSION_FILE.is_file():
        try:
            return BrowseConfig.from_dict(json.loads(SESSION_FILE.read_text()))
        except (json.JSONDecodeError, OSError):
            pass
    return read_config()


class ExtensionHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        return

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/config":
            body = json.dumps(_load_session_config().to_dict()).encode()
            self._send_json(body)
            return
        if parsed.path == "/check":
            params = parse_qs(parsed.query)
            host = (params.get("host") or [""])[0]
            config = _load_session_config()
            allowed = (
                config.mode != "strict"
                or is_domain_allowed(host, config.list_type, config.domains)
            )
            self._send_json(json.dumps({"allowed": allowed, "host": host}).encode())
            return
        self.send_error(404)

    def _send_json(self, body: bytes) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def start_extension_server() -> HTTPServer:
    server = HTTPServer(("127.0.0.1", EXTENSION_PORT), ExtensionHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def extension_server_running() -> bool:
    import socket

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.settimeout(0.5)
        sock.connect(("127.0.0.1", EXTENSION_PORT))
        return True
    except OSError:
        return False
    finally:
        sock.close()
