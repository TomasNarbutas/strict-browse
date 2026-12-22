import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from strict_browse.common import paths
from strict_browse.common.config import BrowseConfig, simple_block_config, youtube_whitelist_config
from strict_browse.enforcer import extension_server as server

VIDEO = "dQw4w9WgXcQ"
URL = f"https://www.youtube.com/watch?v={VIDEO}"


class YoutubeTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(hasattr(paths, "YOUTUBE_ALLOWLIST_FILE"))
        from strict_browse.common import youtube_allowlist

        self.store = youtube_allowlist
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "allowlist.json"
        for target, value in (
            ("strict_browse.common.youtube_allowlist.YOUTUBE_ALLOWLIST_FILE", self.path),
            ("strict_browse.enforcer.extension_server.SESSION_FILE", Path(temporary.name) / "session.json"),
        ):
            patcher = patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        for target in ("strict_browse.common.youtube_allowlist._chattr_immutable",
                       "strict_browse.common.youtube_allowlist.os.chown"):
            patcher = patch(target)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.object(server, "read_config", return_value=youtube_whitelist_config())
        self.config = patcher.start()
        self.addCleanup(patcher.stop)

    def request(self, method, path, payload=None):
        body = json.dumps(payload).encode() if payload is not None else b""
        handler = server.ExtensionHandler.__new__(server.ExtensionHandler)
        handler.rfile = io.BytesIO(
            f"{method} {path} HTTP/1.0\r\nContent-Length: {len(body)}\r\n\r\n".encode() + body)
        handler.wfile = io.BytesIO()
        handler.handle_one_request()
        headers, response = handler.wfile.getvalue().split(b"\r\n\r\n", 1)
        return int(headers.split()[1]), json.loads(response)

    def allow(self):
        return self.request("POST", "/youtube/allow", {"videoId": VIDEO, "title": "Test", "url": URL})

    def test_normalization(self):
        for value in (VIDEO, URL, f"https://youtu.be/{VIDEO}?t=4",
                      f"https://m.youtube.com/watch?v={VIDEO}&list=PL123",
                      *(f"https://www.youtube.com/{kind}/{VIDEO}" for kind in ("shorts", "embed", "live"))):
            with self.subTest(value=value):
                self.assertEqual(self.store.normalize_video_id(value), VIDEO)

    def test_rejects_invalid_inputs(self):
        for value in ("short", VIDEO + "\n", VIDEO + "x", "!" * 11,
                      "https://youtube.com/@channel", "https://youtube.com/channel/abcdefghijk",
                      "https://youtube.com/playlist?list=abcdefghijk",
                      f"https://youtube.com.evil/watch?v={VIDEO}",
                      f"https://evil@youtube.com/watch?v={VIDEO}",
                      f"https://youtube.com/watch?v={VIDEO}&v=abcdefghijk"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.store.normalize_video_id(value)

    def test_persists_canonical_record_with_private_permissions(self):
        status, _ = self.allow()
        self.assertEqual(status, 200)
        record = self.store.load_allowlist()[VIDEO]
        self.assertEqual(record["url"], URL)
        self.assertEqual(record["title"], "Test")
        self.assertTrue(record["added_at"])
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_store_is_runtime_scoped(self):
        self.assertEqual(paths.YOUTUBE_ALLOWLIST_FILE, paths.RUN_DIR / "youtube_allowlist.json")

    def test_list_returns_full_metadata_and_original_timestamp(self):
        payload = {"videoId": VIDEO, "title": "Test", "url": URL,
                   "channel": "Channel", "duration": "12:34", "views": "1,234"}
        self.assertEqual(self.request("POST", "/youtube/allow", payload)[0], 200)
        added_at = self.store.load_allowlist()[VIDEO]["added_at"]
        self.assertEqual(self.request("POST", "/youtube/allow", payload)[0], 200)
        self.config.return_value = BrowseConfig()
        self.assertEqual(self.request("GET", "/youtube/list"), (200, [
            {**payload, "added_at": added_at},
        ]))

    def test_optional_metadata_defaults_to_empty_strings(self):
        self.allow()
        record = self.request("GET", "/youtube/list")[1][0]
        for key in ("channel", "duration", "views"):
            self.assertEqual(record[key], "")

    def test_metadata_validates_type_and_length(self):
        for key in ("channel", "duration", "views"):
            for value in (None, False, 123, [], {}, "x" * 201):
                with self.subTest(key=key, value=value):
                    payload = {"videoId": VIDEO, "title": "Test", "url": URL, key: value}
                    self.assertEqual(self.request("POST", "/youtube/allow", payload)[0], 400)
            payload = {"videoId": VIDEO, "title": "Test", "url": URL, key: "x" * 200}
            self.assertEqual(self.request("POST", "/youtube/allow", payload)[0], 200)

    def test_missing_runtime_store_ignores_legacy_file(self):
        legacy = self.path.parent / "state" / "youtube_allowlist.json"
        legacy.parent.mkdir()
        content = json.dumps({VIDEO: self.store.new_video(VIDEO, "Legacy", URL)})
        legacy.write_text(content)
        with patch.object(paths, "STATE_DIR", legacy.parent):
            self.assertEqual(self.request("GET", "/youtube/list"), (200, []))
        self.assertEqual(legacy.read_text(), content)

    def test_add_is_mode_gated(self):
        for config in (BrowseConfig(), BrowseConfig(mode="strict"), simple_block_config(),
                       BrowseConfig(mode="strict", list_type="blacklist", domains=["youtube.com"],
                                    youtube_playback=False),
                       BrowseConfig(mode="strict", list_type="blacklist", domains=["youtube.com", "youtube.com.all"])):
            self.config.return_value = config
            self.assertEqual(self.allow()[0], 403)
        self.assertFalse(self.path.exists())

    def test_session_policy_takes_precedence(self):
        server.SESSION_FILE.write_text(BrowseConfig().to_json())
        self.assertEqual(self.allow()[0], 403)
        self.assertEqual(self.request("GET", "/config")[1]["youtube_mode"], "off")

    def test_bad_payloads_are_rejected(self):
        for payload in ([], None, {"videoId": "bad"},
                        {"videoId": VIDEO, "title": [], "url": URL},
                        {"videoId": VIDEO, "title": "x", "url": "https://youtu.be/abcdefghijk"},
                        {"videoId": VIDEO, "title": "x", "url": "https://youtube.com/@channel"}):
            self.assertEqual(self.request("POST", "/youtube/allow", payload)[0], 400)

    def test_removal_changes_poll_signal_and_denies_open_video(self):
        self.allow()
        self.config.return_value = simple_block_config()
        before = self.request("GET", "/config")[1]
        self.assertEqual(before["youtube_allowlisted_count"], 1)
        self.assertEqual(before["youtube_allowed_ids"], [VIDEO])
        self.assertTrue(self.request("GET", f"/youtube/check?videoId={VIDEO}")[1]["allowed"])
        self.assertEqual(self.request("POST", "/youtube/remove", {"videoId": VIDEO})[0], 200)
        after = self.request("GET", "/config")[1]
        self.assertNotEqual(before["youtube_allowlist_revision"], after["youtube_allowlist_revision"])
        self.assertEqual(after["youtube_allowlisted_count"], 0)
        self.assertEqual(after["youtube_allowed_ids"], [])
        self.assertFalse(self.request("GET", f"/youtube/check?videoId={VIDEO}")[1]["allowed"])

    def test_check_contract_for_stored_and_unknown_ids_in_each_mode(self):
        # Given a persisted approval and each backend mode.
        self.assertEqual(self.allow()[0], 200)
        for config, mode in (
            (BrowseConfig(), "off"),
            (BrowseConfig(mode="strict", list_type="blacklist"), "simple"),
            (youtube_whitelist_config(), "curation"),
            (simple_block_config(), "simple"),
            (BrowseConfig(mode="strict", list_type="blacklist",
                          domains=["youtube.com", "youtube.com.all"]), "blocked"),
            (BrowseConfig(mode="strict", list_type="blacklist", youtube_playback=False,
                          domains=["youtube.com", "youtube.com.all"]), "blocked"),
        ):
            self.config.return_value = config
            for video_id in (VIDEO, "aaaaaaaaaaa"):
                with self.subTest(mode=mode, video_id=video_id, playback=config.youtube_playback):
                    # When checking one video, then only off or a stored simple ID plays.
                    status, result = self.request("GET", f"/youtube/check?videoId={video_id}")
                    self.assertEqual(status, 200)
                    self.assertEqual(result["youtube_mode"], mode)
                    self.assertEqual(result["allowed"], mode == "off" or (mode == "simple" and video_id == VIDEO))
                    self.assertNotIn("youtube_allowed_ids", result)

    def test_config_contains_sorted_ids_and_matching_metadata(self):
        # Given approvals inserted in reverse lexical order.
        self.allow()
        other = "aaaaaaaaaaa"
        self.request("POST", "/youtube/allow", {
            "videoId": other, "title": "Other", "url": f"https://youtu.be/{other}"})
        # When the background polls, then it gets one consistent authorization snapshot.
        status, result = self.request("GET", "/config")
        self.assertEqual(status, 200)
        self.assertEqual(result["youtube_mode"], "curation")
        self.assertEqual(result["youtube_allowed_ids"], [other, VIDEO])
        self.assertEqual(result["youtube_allowlisted_count"], 2)
        self.assertEqual(result["youtube_allowlist_revision"],
                         self.store.allowlist_revision(self.store.load_allowlist()))

    def test_list_follows_insertion_order_not_sorted(self):
        self.allow()
        other = "aaaaaaaaaaa"
        self.request("POST", "/youtube/allow", {
            "videoId": other, "title": "Other", "url": f"https://youtu.be/{other}"})
        status, result = self.request("GET", "/youtube/list")
        self.assertEqual(status, 200)
        self.assertEqual([record["videoId"] for record in result], [VIDEO, other])

    def test_check_rejects_malformed_ids_even_when_off(self):
        self.config.return_value = BrowseConfig()
        for query in ("", "videoId=", "videoId=bad", f"videoId={VIDEO}&videoId={VIDEO}"):
            with self.subTest(query=query):
                self.assertEqual(self.request("GET", f"/youtube/check?{query}")[0], 400)

    def test_host_check_remains_host_only(self):
        self.allow()
        self.config.return_value = simple_block_config()
        self.assertEqual(self.request("GET", f"/check?host=youtube.com&videoId={VIDEO}")[1],
                          {"allowed": False, "host": "youtube.com"})

    def test_host_check_allows_youtube_when_free(self):
        self.config.return_value = BrowseConfig()
        for host in ("youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"):
            with self.subTest(host=host):
                self.assertEqual(self.request("GET", f"/check?host={host}"),
                                 (200, {"allowed": True, "host": host}))

    def test_corrupt_store_fails_closed(self):
        for content in ("{", "[]", '{"bad": {}}'):
            self.path.write_text(content)
            self.assertEqual(self.store.load_allowlist(), {})

    def test_corrupt_metadata_fails_closed(self):
        for key in ("channel", "duration", "views"):
            record = self.store.new_video(VIDEO, "Test", URL)
            record[key] = "x" * 201
            self.path.write_text(json.dumps({VIDEO: record}))
            self.assertEqual(self.store.load_allowlist(), {})
