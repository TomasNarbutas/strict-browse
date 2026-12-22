import json
import tempfile
import unittest
from pathlib import Path

from strict_browse.common.allowlist import is_domain_allowed
from strict_browse.common.config import (
    SIMPLE_BLOCK_DOMAINS,
    BrowseConfig,
    simple_block_config,
    youtube_whitelist_config,
)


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
        self.assertNotIn("youtube.com.all", config.domains)
        self.assertIn("chess.com", config.domains)
        self.assertIn("pornhub.com", config.domains)
        self.assertNotIn("mail.google.com", config.domains)
        self.assertEqual(config.domains, [*SIMPLE_BLOCK_DOMAINS, "youtube.com"])

    def test_youtube_whitelist_preset(self) -> None:
        config = youtube_whitelist_config()
        self.assertEqual(config.mode, "strict")
        self.assertEqual(config.list_type, "blacklist")
        self.assertEqual(config.domains, list(SIMPLE_BLOCK_DOMAINS))
        self.assertNotIn("youtube.com", config.domains)
        self.assertTrue(config.youtube_curation)
        self.assertTrue(config.family_dns)
        self.assertTrue(config.youtube_protection)
        self.assertNotIn("youtube.com.all", config.domains)

    def test_presets_persist_distinct_playback_settings(self) -> None:
        for preset, playback in ((simple_block_config, True), (youtube_whitelist_config, False)):
            with self.subTest(preset=preset.__name__):
                config = BrowseConfig.from_dict(preset().to_dict())
                self.assertEqual(config.youtube_playback, playback)
                self.assertEqual(config.youtube_curation, not playback)

    def test_curation_defaults_false_and_rejects_non_booleans(self) -> None:
        self.assertFalse(BrowseConfig.from_dict({}).youtube_curation)
        for value in ("false", 0, 1, None, [], {}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                BrowseConfig.from_dict({"youtube_curation": value})

    def test_playback_setting_rejects_non_boolean_input(self) -> None:
        with self.assertRaises(ValueError):
            BrowseConfig.from_dict({"youtube_playback": "false"})

    def test_benchmark_presets_are_immediately_enterable(self) -> None:
        from strict_browse.enforcer.api import requires_relaxation

        self.assertFalse(requires_relaxation(youtube_whitelist_config(), simple_block_config()))
        self.assertFalse(requires_relaxation(simple_block_config(), youtube_whitelist_config()))
        sneakier = simple_block_config()
        sneakier.domains.append("example.com")
        self.assertTrue(requires_relaxation(sneakier, youtube_whitelist_config()))


class FolderStoreTests(unittest.TestCase):
    def test_new_folder_normalizes_domains(self) -> None:
        from strict_browse.common.folders import new_folder

        folder = new_folder("Social", ["https://www.youtube.com/"])
        self.assertEqual(folder["domains"], ["youtube.com"])


if __name__ == "__main__":
    unittest.main()
