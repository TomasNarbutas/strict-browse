import runpy
import unittest
from pathlib import Path
from unittest.mock import patch

from strict_browse.common.config import BrowseConfig
from strict_browse.enforcer.session import GateError
from strict_browse.gate.client import GateClient, RetryAfter


class GateClientDelayTests(unittest.TestCase):
    @patch("strict_browse.gate.client.request")
    def test_remaining_is_server_reported_and_reuses_token(self, request):
        client = GateClient()
        client.token = "test-token"
        request.side_effect = [
            {"ok": False, "error": "retry_after:37"}, {"ok": True},
        ]
        with self.assertRaises(RetryAfter) as caught:
            client.apply_free()
        self.assertEqual(caught.exception.seconds, 37)
        client.apply_free()
        self.assertEqual(request.call_count, 2)
        request.assert_called_with("apply_free", token="test-token")

    @patch("strict_browse.gate.client.request", return_value={"ok": False, "error": "retry_after:1"})
    def test_strict_uses_same_retry_contract(self, request):
        client = GateClient()
        client.token = "test-token"
        with self.assertRaises(RetryAfter) as caught:
            client.apply_strict(BrowseConfig("strict", "blacklist", []))
        self.assertEqual(caught.exception.seconds, 1)

    @patch("strict_browse.gate.client.request", return_value={"ok": False, "error": "lockdown is active"})
    def test_lockdown_error_is_not_a_retry(self, request):
        client = GateClient()
        client.token = "test-token"
        with self.assertRaises(GateError) as caught:
            client.apply_free()
        self.assertNotIsInstance(caught.exception, RetryAfter)

    @patch("strict_browse.enforcer.apply_engine.apply_free")
    @patch("time.sleep")
    @patch("os.geteuid", return_value=0)
    @patch("strict_browse.gate.client.request")
    def test_cli_free_waits_through_enforcer_without_direct_apply(self, request, uid, sleep, apply_free):
        request.side_effect = [
            {"ok": True, "token": "cli-token"},
            {"ok": False, "error": "retry_after:60"},
            {"ok": True},
        ]
        cli = Path(__file__).resolve().parents[1] / "bin" / "strict-browse"
        with patch("sys.argv", [str(cli), "free"]):
            main = runpy.run_path(str(cli))["main"]
            self.assertEqual(main(), 0)
        sleep.assert_called_once_with(60)
        apply_free.assert_not_called()
        request.assert_called_with("apply_free", token="cli-token")
