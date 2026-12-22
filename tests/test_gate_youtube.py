import io
import json
import socket
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from strict_browse.common import youtube_allowlist as store
from strict_browse.common.config import BrowseConfig
from strict_browse.enforcer import api, extension_server, session
from strict_browse.gate.client import GateClient


VIDEO = "dQw4w9WgXcQ"
OTHER = "abcdefghijk"


class GateYoutubeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        for target, value in (
            ("strict_browse.common.youtube_allowlist.YOUTUBE_ALLOWLIST_FILE", root / "videos.json"),
            ("strict_browse.enforcer.session.TOKEN_FILE", root / "gate.token"),
            ("strict_browse.enforcer.session.RUN_DIR", root),
        ):
            self.enterContext(patch(target, value))
        self.enterContext(patch.object(store, "_chattr_immutable"))
        self.enterContext(patch.object(store.os, "chown"))
        self.lockdown = self.enterContext(patch.object(api, "lockdown_state", return_value={"active": False}))
        self.enterContext(patch.object(extension_server, "_load_session_config", return_value=BrowseConfig(
            "strict", "blacklist", ["youtube.com"])))
        session.TOKEN_FILE.write_text("test-token")
        self.token = "test-token"
        self.records = {video_id: store.new_video(video_id, f"Title {video_id}", f"https://youtu.be/{video_id}")
                        for video_id in (VIDEO, OTHER)}
        store.save_allowlist(self.records)

    def send(self, command, **kwargs):
        return api.EnforcerAPI().handle({"cmd": command, "token": self.token, **kwargs})

    def http(self, method, path, payload=None):
        body = json.dumps(payload).encode() if payload is not None else b""
        handler = extension_server.ExtensionHandler.__new__(extension_server.ExtensionHandler)
        handler.rfile = io.BytesIO(
            f"{method} {path} HTTP/1.0\r\nContent-Length: {len(body)}\r\n\r\n".encode() + body)
        handler.wfile = io.BytesIO()
        handler.handle_one_request()
        return json.loads(handler.wfile.getvalue().split(b"\r\n\r\n", 1)[1])

    def test_list_returns_canonical_records_without_consuming_token(self):
        response = self.send("list_youtube_whitelist")
        self.assertTrue(response["ok"])
        self.assertCountEqual(response["videos"], [
            {"video_id": video_id, "title": record["title"], "url": record["url"]}
            for video_id, record in self.records.items()
        ])
        session.validate_token(self.token)

    def test_both_commands_require_valid_token(self):
        for command in ("list_youtube_whitelist", "remove_youtube_whitelist"):
            for token in ("", "wrong"):
                with self.subTest(command=command, token=token):
                    response = self.send(command, token=token, config={"video_id": VIDEO})
                    self.assertEqual(response, {"ok": False, "error": "Invalid gate session token."})
        self.assertEqual(store.load_allowlist(), self.records)

    def test_lockdown_and_scoped_tokens_are_rejected(self):
        for command in ("list_youtube_whitelist", "remove_youtube_whitelist"):
            with self.subTest(command=command):
                self.lockdown.return_value = {"active": True}
                self.assertEqual(self.send(command, config={"video_id": VIDEO})["error"], "lockdown is active")
                self.lockdown.return_value = {"active": False}
                session.TOKEN_FILE.write_text(self.token + ":lockdown")
                response = self.send(command, token=self.token + ":lockdown", config={"video_id": VIDEO})
                session.TOKEN_FILE.write_text(self.token)
                self.assertFalse(response["ok"])
        self.assertEqual(store.load_allowlist(), self.records)
        session.validate_token(self.token)

    def test_remove_changes_http_revision_count_and_check_without_delay(self):
        before = self.http("GET", "/config")
        response = self.send("remove_youtube_whitelist", config={"video_id": VIDEO})
        self.assertTrue(response["ok"])
        after = self.http("GET", "/config")
        self.assertNotEqual(before["youtube_allowlist_revision"], response["revision"])
        self.assertEqual(after["youtube_allowlist_revision"], response["revision"])
        self.assertEqual(after["youtube_allowlisted_count"], 1)
        self.assertEqual(after["youtube_mode"], "simple")
        self.assertFalse(self.http("GET", f"/youtube/check?videoId={VIDEO}")["allowed"])
        self.assertTrue(self.http("GET", f"/youtube/check?videoId={OTHER}")["allowed"])
        session.validate_token(self.token)

    def test_camelcase_id_is_accepted(self):
        self.assertTrue(self.send("remove_youtube_whitelist", config={"videoId": VIDEO})["ok"])
        self.assertNotIn(VIDEO, store.load_allowlist())

    def test_top_level_video_id_is_accepted(self):
        self.assertTrue(self.send("remove_youtube_whitelist", videoId=VIDEO)["ok"])
        self.assertNotIn(VIDEO, store.load_allowlist())

    def test_store_failure_is_reported_without_consuming_token(self):
        with patch.object(api, "save_allowlist", side_effect=OSError("Read-only store")):
            response = self.send("remove_youtube_whitelist", config={"video_id": VIDEO})
        self.assertEqual(response, {"ok": False, "error": "Read-only store"})
        self.assertEqual(store.load_allowlist(), self.records)
        session.validate_token(self.token)

    def test_invalid_id_is_rejected_without_writing_or_consuming(self):
        for payload in ({}, {"video_id": "bad"}, {"video_id": VIDEO + "\n"},
                        {"videoId": None}, {"video_id": 123}, [], None):
            with self.subTest(payload=payload):
                self.assertFalse(self.send("remove_youtube_whitelist", config=payload)["ok"])
        self.assertEqual(store.load_allowlist(), self.records)
        session.validate_token(self.token)

    def test_missing_video_is_idempotent_like_http_remove(self):
        response = self.send("remove_youtube_whitelist", config={"video_id": "01234567890"})
        self.assertTrue(response["ok"])
        self.assertEqual(response["revision"], store.allowlist_revision(self.records))

    def test_http_remove_is_reflected_in_socket_list(self):
        self.assertTrue(self.http("POST", "/youtube/remove", {"videoId": VIDEO})["ok"])
        self.assertEqual([video["video_id"] for video in self.send("list_youtube_whitelist")["videos"]], [OTHER])

    def test_http_mutations_share_socket_request_lock(self):
        with patch.object(extension_server, "save_allowlist", side_effect=lambda records: self.assertTrue(
                api._REQUEST_LOCK.locked())):
            self.assertTrue(self.http("POST", "/youtube/remove", {"videoId": VIDEO})["ok"])

    def test_client_roundtrip_over_unix_socket(self):
        def transport(command, **kwargs):
            client, server = socket.socketpair()
            worker = threading.Thread(target=api._handle_client, args=(server,))
            worker.start()
            try:
                with client:
                    client.settimeout(2)
                    client.sendall((json.dumps({"cmd": command, **kwargs}) + "\n").encode())
                    with client.makefile("r") as stream:
                        return json.loads(stream.readline())
            finally:
                worker.join(timeout=2)
        client = GateClient()
        client.token = self.token
        with patch("strict_browse.gate.client.request", side_effect=transport):
            self.assertEqual(len(client.list_youtube_whitelist()), 2)
            client.remove_youtube_whitelist(VIDEO)
            self.assertEqual([video["video_id"] for video in client.list_youtube_whitelist()], [OTHER])

    def test_client_requires_token_for_list_and_remove(self):
        client = GateClient()
        with patch("strict_browse.gate.client.request") as request:
            with self.assertRaises(session.GateError):
                client.list_youtube_whitelist()
            with self.assertRaises(session.GateError):
                client.remove_youtube_whitelist(VIDEO)
        request.assert_not_called()

    def test_client_propagates_server_rejections(self):
        client = GateClient()
        client.token = self.token
        with patch("strict_browse.gate.client.request", return_value={"ok": False, "error": "lockdown is active"}):
            with self.assertRaisesRegex(session.GateError, "lockdown is active"):
                client.list_youtube_whitelist()
            with self.assertRaisesRegex(session.GateError, "lockdown is active"):
                client.remove_youtube_whitelist(VIDEO)
