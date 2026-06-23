import unittest

from strict_browse.gate.cosmic_shortcuts import GATE_DISABLE_ENTRIES, _wrap_custom_entries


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


if __name__ == "__main__":
    unittest.main()
