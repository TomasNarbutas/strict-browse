import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from strict_browse.common.config import BrowseConfig, simple_block_config
from strict_browse.enforcer import apply_engine
from strict_browse.enforcer import extension_server
from strict_browse.enforcer import firefox_policy


class PauseTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.flag = Path(tmp.name) / "paused"
        for module in (apply_engine, firefox_policy, extension_server):
            patcher = patch.object(module, "PAUSE_FILE", self.flag)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_not_paused_by_default(self) -> None:
        self.assertFalse(apply_engine.is_paused())
        self.assertIsNotNone(firefox_policy.website_filter_for_config(simple_block_config()))

    def test_pause_tears_down_and_reports_free(self) -> None:
        with (
            patch.object(apply_engine, "stop_dnsmasq") as stop,
            patch.object(apply_engine, "clear_nftables") as nft,
            patch.object(apply_engine, "clear_resolved_override") as resolved,
            patch.object(apply_engine, "write_firefox_policies") as policies,
            patch.object(apply_engine, "ensure_dirs"),
        ):
            apply_engine.pause()
        self.assertTrue(self.flag.is_file())
        stop.assert_called_once()
        nft.assert_called_once()
        resolved.assert_called_once()
        policies.assert_called_once()
        self.assertTrue(apply_engine.is_paused())
        self.assertIsNone(firefox_policy.website_filter_for_config(simple_block_config()))
        self.assertEqual(extension_server._load_session_config(), BrowseConfig())

    def test_unpause_clears_flag(self) -> None:
        self.flag.touch()
        self.assertTrue(apply_engine.is_paused())
        apply_engine.unpause()
        self.assertFalse(self.flag.is_file())
        self.assertFalse(apply_engine.is_paused())
        self.assertIsNotNone(firefox_policy.website_filter_for_config(simple_block_config()))


if __name__ == "__main__":
    unittest.main()
