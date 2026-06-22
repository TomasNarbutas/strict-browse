#!/usr/bin/env python3
"""Serve strict-browse session config to the Firefox companion extension."""

from __future__ import annotations

import json
import os
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlparse

_DIR = os.path.dirname(os.path.abspath(__file__))
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

from builtin_allowlist import is_domain_allowed

SESSION_FILE = Path("/run/strict-browse/session.json")
HOST = "127.0.0.1"
PORT = 17543


def is_allowed(hostname: str, config: dict) -> bool:
    if config.get("mode") != "strict":
        return True
    return is_domain_allowed(
        hostname,
        config.get("list_type", "whitelist"),
        config.get("domains", []),
    )


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        return

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/config":
            self._serve_config()
            return
        if parsed.path == "/check":
            self._serve_check(parsed.query)
            return
        self.send_error(404)

    def _load_config(self) -> dict:
        if SESSION_FILE.is_file():
            return json.loads(SESSION_FILE.read_text())
        return {"mode": "free", "list_type": "whitelist", "domains": []}

    def _serve_config(self) -> None:
        body = json.dumps(self._load_config()).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _serve_check(self, query: str) -> None:
        from urllib.parse import parse_qs

        params = parse_qs(query)
        host = (params.get("host") or [""])[0]
        config = self._load_config()
        allowed = is_allowed(host, config)
        body = json.dumps({"allowed": allowed, "host": host}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> int:
    server = HTTPServer((HOST, PORT), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
