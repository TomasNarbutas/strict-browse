import tempfile
import unittest
from pathlib import Path

from strict_browse.gate import cosmic_shortcuts as cs
from strict_browse.gate.cosmic_shortcuts import GATE_DISABLE_ENTRIES, _wrap_custom_entries

BRACED_BODY = '{\n    (modifiers: [Super], key: "t"): Spawn("alacritty"),\n}\n'


class CosmicShortcutTests(unittest.TestCase):
    def test_wrap_empty_custom_file(self) -> None:
        wrapped = _wrap_custom_entries("")
        self.assertIn("Super", wrapped)
        self.assertIn("Disable", wrapped)
        self.assertTrue(wrapped.strip().startswith("{"))
        self.assertTrue(wrapped.strip().endswith("}"))

    def test_wrap_preserves_existing_entry(self) -> None:
        existing = """(
    modifiers: [Ctrl, Alt],
    key: "t",
): Spawn("foo"),
"""
        wrapped = _wrap_custom_entries(existing)
        self.assertIn('Spawn("foo")', wrapped)
        self.assertIn(GATE_DISABLE_ENTRIES.strip().splitlines()[0], wrapped)

    def test_wrap_braced_body_not_double_wrapped(self) -> None:
        wrapped = _wrap_custom_entries(BRACED_BODY)
        self.assertEqual(wrapped.count("{"), 1)
        self.assertNotIn(",,", wrapped)
        self.assertIn('key: "t"', wrapped)


class InstallRestoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self._orig = (cs.CUSTOM_FILE, cs.BACKUP_FILE, cs.cosmic_available)
        cs.CUSTOM_FILE = root / "custom"
        cs.BACKUP_FILE = root / "backup"
        cs.cosmic_available = lambda: True

    def tearDown(self) -> None:
        cs.CUSTOM_FILE, cs.BACKUP_FILE, cs.cosmic_available = self._orig
        self._tmp.cleanup()

    def test_install_restore_roundtrip(self) -> None:
        cs.CUSTOM_FILE.write_text(BRACED_BODY)
        cs.install()
        self.assertNotEqual(cs.CUSTOM_FILE.read_text(), BRACED_BODY)
        cs.restore()
        self.assertEqual(cs.CUSTOM_FILE.read_text(), BRACED_BODY)
        self.assertFalse(cs.BACKUP_FILE.exists())

    def test_install_after_crash_keeps_clean_backup(self) -> None:
        cs.CUSTOM_FILE.write_text(BRACED_BODY)
        cs.install()
        cs.install()
        cs.restore()
        self.assertEqual(cs.CUSTOM_FILE.read_text(), BRACED_BODY)


if __name__ == "__main__":
    unittest.main()
