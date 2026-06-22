import json
import unittest

from enforcer.builtin_allowlist import (
    effective_allowlist,
    effective_blacklist,
    is_builtin_domain,
    is_domain_allowed,
)


class BuiltinAllowlistTests(unittest.TestCase):
    def test_cursor_api_hosts_are_builtin(self) -> None:
        self.assertTrue(is_builtin_domain("api2.cursor.sh"))
        self.assertTrue(is_builtin_domain("marketplace.cursorapi.com"))

    def test_whitelist_merges_cursor_domains(self) -> None:
        merged = effective_allowlist(["google.com"])
        self.assertIn("google.com", merged)
        self.assertIn("cursor.com", merged)
        self.assertIn("cursor.sh", merged)

    def test_blacklist_ignores_cursor_domains(self) -> None:
        blocked = effective_blacklist(["reddit.com", "cursor.com"])
        self.assertEqual(blocked, ["reddit.com"])

    def test_whitelist_allows_cursor_without_user_entry(self) -> None:
        config_domains = ["google.com"]
        self.assertTrue(is_domain_allowed("api3.cursor.sh", "whitelist", config_domains))
        self.assertFalse(is_domain_allowed("reddit.com", "whitelist", config_domains))


if __name__ == "__main__":
    unittest.main()
