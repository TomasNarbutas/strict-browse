import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from strict_browse.enforcer.session import (
    GateError,
    can_open_gate_manually,
    clear_gate_used,
    gate_already_used,
    mark_gate_used,
    require_gate_available,
)


class GateSessionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.marker = Path(self.tmp.name) / "gate-used-test"
        patcher = patch("strict_browse.enforcer.session.gate_used_marker", return_value=self.marker)
        self.addCleanup(patcher.stop)
        patcher.start()
        clear_gate_used()

    def tearDown(self) -> None:
        clear_gate_used()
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


if __name__ == "__main__":
    unittest.main()
