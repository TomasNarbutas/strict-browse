import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from strict_browse.common import lockdown


class LockdownTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._orig = lockdown.LOCKDOWN_FILE
        lockdown.LOCKDOWN_FILE = Path(self._tmp.name) / "lockdown.json"

    def tearDown(self) -> None:
        lockdown.LOCKDOWN_FILE = self._orig
        self._tmp.cleanup()

    def test_inactive_without_file(self) -> None:
        self.assertEqual(lockdown.lockdown_state(), {"active": False})

    def test_active_after_write(self) -> None:
        until = datetime.now() + timedelta(hours=2)
        lockdown.write_lockdown(until)
        state = lockdown.lockdown_state()
        self.assertTrue(state["active"])
        self.assertGreater(state["remaining"], 7000)
        self.assertLess(state["remaining"], 7200)

    def test_expired_lockdown_clears(self) -> None:
        lockdown.write_lockdown(datetime.now() - timedelta(minutes=1))
        self.assertEqual(lockdown.lockdown_state(), {"active": False})
        self.assertFalse(lockdown.LOCKDOWN_FILE.exists())

    def test_corrupt_file_inactive(self) -> None:
        lockdown.LOCKDOWN_FILE.parent.mkdir(parents=True, exist_ok=True)
        lockdown.LOCKDOWN_FILE.write_text("not json")
        self.assertEqual(lockdown.lockdown_state(), {"active": False})

    def test_write_read_roundtrip(self) -> None:
        until = datetime.now().replace(microsecond=0) + timedelta(days=1)
        lockdown.write_lockdown(until)
        data = json.loads(lockdown.LOCKDOWN_FILE.read_text())
        self.assertEqual(datetime.fromisoformat(data["until"]), until)


if __name__ == "__main__":
    unittest.main()
