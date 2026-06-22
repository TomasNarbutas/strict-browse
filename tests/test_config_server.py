import unittest

from enforcer.config_server import is_allowed


class ConfigServerTests(unittest.TestCase):
    def test_free_mode_allows_all(self) -> None:
        self.assertTrue(is_allowed("reddit.com", {"mode": "free"}))

    def test_whitelist_blocks_unknown(self) -> None:
        config = {"mode": "strict", "list_type": "whitelist", "domains": ["google.com"]}
        self.assertTrue(is_allowed("api2.cursor.sh", config))
        self.assertFalse(is_allowed("reddit.com", config))

    def test_blacklist_blocks_listed(self) -> None:
        config = {"mode": "strict", "list_type": "blacklist", "domains": ["reddit.com"]}
        self.assertFalse(is_allowed("www.reddit.com", config))
        self.assertTrue(is_allowed("google.com", config))

    def test_check_logic_for_blocked_host(self) -> None:
        config = {
            "mode": "strict",
            "list_type": "whitelist",
            "domains": ["google.com"],
        }
        self.assertFalse(is_allowed("reddit.com", config))


if __name__ == "__main__":
    unittest.main()
