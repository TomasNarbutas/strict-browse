import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from strict_browse.enforcer import session
from strict_browse.enforcer.session import (
    GateError,
    can_open_gate_manually,
    clear_gate_used,
    gate_already_used,
    mark_gate_used,
    open_gate,
    require_gate_available,
    token_is_lockdown_scoped,
)


class GateSessionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.marker = Path(self.tmp.name) / "gate-used-test"
        patcher = patch("strict_browse.enforcer.session.gate_used_marker", return_value=self.marker)
        self.addCleanup(patcher.stop)
        patcher.start()
        self._orig_run_dir, self._orig_token_file = session.RUN_DIR, session.TOKEN_FILE
        session.RUN_DIR = Path(self.tmp.name)
        session.TOKEN_FILE = Path(self.tmp.name) / "gate.token"
        config_patcher = patch("strict_browse.common.config.read_config")
        self.config = config_patcher.start()
        self.addCleanup(config_patcher.stop)
        from strict_browse.common.config import BrowseConfig
        self.config.return_value = BrowseConfig()
        lockdown_patcher = patch("strict_browse.common.lockdown.lockdown_state", return_value={"active": False})
        lockdown_patcher.start()
        self.addCleanup(lockdown_patcher.stop)
        clear_gate_used()

    def tearDown(self) -> None:
        clear_gate_used()
        session.RUN_DIR, session.TOKEN_FILE = self._orig_run_dir, self._orig_token_file
        self.tmp.cleanup()

    def test_strict_locks_gate_for_session(self) -> None:
        mark_gate_used()
        self.assertTrue(gate_already_used())
        with self.assertRaises(GateError):
            require_gate_available()

    def test_free_clears_gate_lock(self) -> None:
        mark_gate_used()
        clear_gate_used()
        self.assertFalse(gate_already_used())
        require_gate_available()

    @patch("strict_browse.common.config.read_config")
    def test_manual_open_only_in_free_mode(self, read_config_mock) -> None:
        from strict_browse.common.config import BrowseConfig

        read_config_mock.return_value = BrowseConfig(mode="free")
        self.assertTrue(can_open_gate_manually())

        read_config_mock.return_value = BrowseConfig(mode="strict")
        self.assertFalse(can_open_gate_manually())

        read_config_mock.return_value = BrowseConfig(mode="free")
        mark_gate_used()
        self.assertFalse(can_open_gate_manually())

    def test_normal_open_issues_unscoped_token(self) -> None:
        token = open_gate()
        self.assertFalse(token_is_lockdown_scoped(token))

    @patch("strict_browse.common.lockdown.lockdown_state", return_value={"active": False})
    @patch("strict_browse.common.config.read_config")
    def test_simple_and_legacy_filter_block_manual_return(self, read_config_mock, _lockdown) -> None:
        from dataclasses import replace
        from strict_browse.common.config import simple_block_config

        for config in (simple_block_config(), replace(simple_block_config(), youtube_playback=False)):
            with self.subTest(config=config):
                read_config_mock.return_value = config
                clear_gate_used()
                self.assertFalse(can_open_gate_manually())
                mark_gate_used()
                self.assertFalse(can_open_gate_manually())
                with self.assertRaises(GateError):
                    open_gate()
                self.assertTrue(gate_already_used())

    @patch("strict_browse.common.lockdown.lockdown_state", return_value={"active": True})
    @patch("strict_browse.common.config.read_config")
    def test_lockdown_blocks_preset_manual_return(self, read_config_mock, _lockdown) -> None:
        from strict_browse.common.config import youtube_whitelist_config

        read_config_mock.return_value = youtube_whitelist_config()
        self.assertFalse(can_open_gate_manually())

    def test_token_clock_is_bound_and_consumed(self) -> None:
        with patch("strict_browse.enforcer.session.time.monotonic", return_value=100):
            open_gate()
            self.assertEqual(session.relaxation_remaining(), 60)
        with patch("strict_browse.enforcer.session.time.monotonic", return_value=159.1):
            self.assertEqual(session.relaxation_remaining(), 1)
        with patch("strict_browse.enforcer.session.time.monotonic", return_value=160):
            self.assertEqual(session.relaxation_remaining(), 0)
        timestamp = session.TOKEN_FILE.with_name("token_created_at")
        self.assertEqual(timestamp.stat().st_mode & 0o777, 0o600)
        session.consume_token()
        self.assertFalse(timestamp.exists())

    def test_curation_can_reopen_without_clearing_marker(self) -> None:
        from strict_browse.common.config import youtube_whitelist_config
        self.config.return_value = youtube_whitelist_config()
        self.config.return_value.domains.reverse()
        mark_gate_used()
        self.assertTrue(can_open_gate_manually())
        self.assertFalse(token_is_lockdown_scoped(open_gate()))
        self.assertTrue(gate_already_used())

    def test_legacy_simple_preset_cannot_reopen(self) -> None:
        from strict_browse.common.config import simple_block_config
        config = simple_block_config()
        config.domains.append("youtube.com.all")
        config.domains.reverse()
        self.config.return_value = config
        mark_gate_used()
        self.assertFalse(can_open_gate_manually())
        with self.assertRaises(GateError):
            open_gate()
        self.assertTrue(gate_already_used())

    def test_custom_strict_cannot_reopen_after_use(self) -> None:
        from strict_browse.common.config import BrowseConfig
        self.config.return_value = BrowseConfig(mode="strict", domains=["example.com"])
        mark_gate_used()
        self.assertFalse(can_open_gate_manually())
        with self.assertRaises(GateError):
            open_gate()

    def test_force_open_bypasses_used_marker(self) -> None:
        mark_gate_used()
        with self.assertRaises(GateError):
            open_gate()
        token = open_gate(force=True)
        self.assertTrue(token_is_lockdown_scoped(token))
        self.assertEqual(session.TOKEN_FILE.read_text(), token)


if __name__ == "__main__":
    unittest.main()
