import json
import tempfile
import unittest
from pathlib import Path

from strict_browse.common.allowlist import is_domain_allowed
from strict_browse.common.config import BrowseConfig, simple_block_config


class ConfigServerLogicTests(unittest.TestCase):
    def test_free_mode_allows_all(self) -> None:
        config = BrowseConfig(mode="free")
        self.assertNotEqual(config.mode, "strict")

    def test_whitelist_blocks_unknown(self) -> None:
        self.assertFalse(is_domain_allowed("blocked.com", "whitelist", ["allowed.com"]))

    def test_blacklist_blocks_listed(self) -> None:
        self.assertFalse(is_domain_allowed("blocked.com", "blacklist", ["blocked.com"]))

    def test_simple_block_preset(self) -> None:
        config = simple_block_config()
        self.assertEqual(config.mode, "strict")
        self.assertEqual(config.list_type, "blacklist")
        self.assertIn("youtube.com", config.domains)
        self.assertIn("reddit.com", config.domains)
        self.assertEqual(len(config.domains), 6)


class FolderStoreTests(unittest.TestCase):
    def test_new_folder_normalizes_domains(self) -> None:
        from strict_browse.common.folders import new_folder

        folder = new_folder("Social", ["https://www.youtube.com/"])
        self.assertEqual(folder["domains"], ["youtube.com"])


if __name__ == "__main__":
    unittest.main()
