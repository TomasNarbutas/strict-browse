"""HTTP server for the Firefox companion extension."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

from strict_browse.common.allowlist import is_domain_allowed, is_permanently_blocked, navigation_blocked_hosts
from strict_browse.common.config import BrowseConfig, read_config
from strict_browse.common.paths import EXTENSION_PORT, PAUSE_FILE, SESSION_FILE
from strict_browse.common.youtube_allowlist import (
    allowlist_revision, load_allowlist, new_video, save_allowlist, validate_video_id,
)
from strict_browse.enforcer.api import _REQUEST_LOCK


def _load_session_config() -> BrowseConfig:
    if PAUSE_FILE.is_file():
        return BrowseConfig()
    if SESSION_FILE.is_file():
        try:
            data = json.loads(SESSION_FILE.read_text())
            if isinstance(data, dict):
                return BrowseConfig.from_dict(data)
        except (ValueError, TypeError, OSError):
            pass
    return read_config()


def _youtube_mode(config: BrowseConfig) -> str:
    if config.youtube_curation:
        return "curation"
    if config.mode != "strict":
        return "off"
    if "youtube.com.all" in config.domains or not config.youtube_playback:
        return "blocked"
    return "simple"


class ExtensionHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        return

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/youtube/list":
            self._send_json(json.dumps([
                {"videoId": video_id, **record} for video_id, record in load_allowlist().items()
            ]).encode())
            return
        if parsed.path == "/config":
            config = _load_session_config()
            payload = config.to_dict()
            payload["navigation_blocked_hosts"] = navigation_blocked_hosts(
                config.domains, config.list_type if config.mode == "strict" else "free"
            )
            records = load_allowlist()
            payload["youtube_mode"] = _youtube_mode(config)
            payload["youtube_allowed_ids"] = sorted(records)
            payload["youtube_allowlisted_count"] = len(records)
            payload["youtube_allowlist_revision"] = allowlist_revision(records)
            body = json.dumps(payload).encode()
            self._send_json(body)
            return
        if parsed.path == "/check":
            params = parse_qs(parsed.query)
            host = (params.get("host") or [""])[0]
            config = _load_session_config()
            allowed = not is_permanently_blocked(host) and (
                config.mode != "strict"
                or is_domain_allowed(
                    host, config.list_type, config.domains
                )
            )
            self._send_json(json.dumps({"allowed": allowed, "host": host}).encode())
            return
        if parsed.path == "/youtube/check":
            try:
                ids = parse_qs(parsed.query, keep_blank_values=True).get("videoId", [])
                if len(ids) != 1:
                    raise ValueError("Expected one videoId")
                video_id = validate_video_id(ids[0])
            except ValueError as error:
                self._send_json(json.dumps({"error": str(error)}).encode(), 400)
                return
            mode = _youtube_mode(_load_session_config())
            records = load_allowlist()
            allowed = mode == "off" or (mode == "simple" and video_id in records)
            self._send_json(json.dumps({"videoId": video_id, "allowed": allowed,
                                       "youtube_mode": mode,
                                       "youtube_allowlist_revision": allowlist_revision(records)}).encode())
            return
        self.send_error(404)

    def do_POST(self) -> None:
        with _REQUEST_LOCK:
            self._do_POST()

    def _do_POST(self) -> None:
        path = urlparse(self.path).path
        if path not in {"/youtube/allow", "/youtube/remove"}:
            self.send_error(404)
            return
        if path == "/youtube/allow" and _youtube_mode(_load_session_config()) != "curation":
            self._send_json(b'{"error":"YouTube curation mode required"}', 403)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 16384 or self.headers.get("Transfer-Encoding"):
                raise ValueError("Expected a JSON body of at most 16384 bytes")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict) or not isinstance(data.get("videoId"), str):
                raise ValueError("Expected videoId string")
            video_id = validate_video_id(data["videoId"])
            records = load_allowlist()
            if path == "/youtube/allow":
                if not isinstance(data.get("title"), str) or not isinstance(data.get("url"), str):
                    raise ValueError("Expected title and url strings")
                record = new_video(video_id, data["title"], data["url"],
                                   channel=data.get("channel", ""),
                                   duration=data.get("duration", ""), views=data.get("views", ""))
                if video_id in records:
                    record["added_at"] = records[video_id]["added_at"]
                records[video_id] = record
            else:
                records.pop(video_id, None)
            save_allowlist(records)
        except ValueError as error:
            self._send_json(json.dumps({"error": str(error)}).encode(), 400)
            return
        except OSError:
            self._send_json(b'{"error":"Could not persist YouTube allowlist"}', 500)
            return
        self._send_json(json.dumps({"ok": True, "youtube_allowlisted_count": len(records),
                                   "youtube_allowlist_revision": allowlist_revision(records)}).encode())

    def _send_json(self, body: bytes, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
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
