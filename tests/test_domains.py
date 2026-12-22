import unittest

from strict_browse.common.allowlist import (
    effective_allowlist,
    effective_blacklist,
    is_builtin_domain,
    is_domain_allowed,
    navigation_blocked_hosts,
)
from strict_browse.common.domains import normalize_domain, normalize_domain_list


class NormalizeDomainTests(unittest.TestCase):
    def test_strips_scheme_and_path(self) -> None:
        self.assertEqual(normalize_domain("https://google.com/path"), "google.com")

    def test_strips_www(self) -> None:
        self.assertEqual(normalize_domain("www.google.com"), "google.com")

    def test_accepts_youtube_all_pseudo_domain(self) -> None:
        self.assertEqual(normalize_domain("youtube.com.all"), "youtube.com.all")

    def test_rejects_invalid(self) -> None:
        self.assertIsNone(normalize_domain("not a domain"))
        self.assertIsNone(normalize_domain(""))

    def test_dedupes_list(self) -> None:
        self.assertEqual(
            normalize_domain_list(["google.com", "https://www.google.com/", "gemini.google.com"]),
            ["gemini.google.com", "google.com"],
        )


class BuiltinAllowlistTests(unittest.TestCase):
    def test_whitelist_merges_cursor_domains(self) -> None:
        merged = effective_allowlist(["example.com"])
        self.assertIn("example.com", merged)
        self.assertIn("cursor.com", merged)

    def test_blacklist_tiktok_includes_base_domain(self) -> None:
        blocked = effective_blacklist(["tiktok.com"])
        self.assertIn("tiktok.com", blocked)
        self.assertIn("tiktokcdn.com", blocked)
        self.assertFalse(is_domain_allowed("tiktok.com", "blacklist", ["tiktok.com"]))
        self.assertFalse(is_domain_allowed("www.tiktok.com", "blacklist", ["tiktok.com"]))

    def test_blacklist_facebook_includes_base_domain(self) -> None:
        blocked = effective_blacklist(["facebook.com"])
        self.assertIn("facebook.com", blocked)
        self.assertFalse(is_domain_allowed("facebook.com", "blacklist", ["facebook.com"]))

    def test_navigation_blocked_hosts_includes_youtube_not_cdn(self) -> None:
        hosts = navigation_blocked_hosts(["youtube.com", "tiktok.com"], "blacklist")
        self.assertIn("youtube.com", hosts)
        self.assertIn("youtu.be", hosts)
        self.assertNotIn("googlevideo.com", hosts)
        self.assertIn("tiktok.com", hosts)
        for list_type in ("whitelist", "free"):
            hosts = navigation_blocked_hosts([], list_type)
            self.assertNotIn("youtube.com", hosts)
            self.assertNotIn("youtu.be", hosts)
            self.assertNotIn("googlevideo.com", hosts)

    def test_website_filter_does_not_block_youtube_without_explicit_entry(self) -> None:
        from strict_browse.common.config import BrowseConfig
        from strict_browse.enforcer.firefox_policy import website_filter_for_config

        for mode, list_type in (("strict", "blacklist"), ("strict", "whitelist"), ("free", "whitelist")):
            with self.subTest(mode=mode, list_type=list_type):
                config = BrowseConfig(mode=mode, list_type=list_type, domains=["tiktok.com"])
                website_filter = website_filter_for_config(config)
                assert website_filter is not None
                block = website_filter["Block"]
                if mode == "strict" and list_type == "whitelist":
                    self.assertEqual(block, ["*://*/*"])
                else:
                    self.assertNotIn("*://youtube.com/*", block)
                    self.assertNotIn("*://youtu.be/*", block)
                    self.assertNotIn("*://googlevideo.com/*", block)
                self.assertNotIn("*://youtube.com/*", website_filter.get("Exceptions", []))
                self.assertNotIn("*://youtu.be/*", website_filter.get("Exceptions", []))

    def test_blacklist_youtube_com_only_blocks_site(self) -> None:
        blocked = effective_blacklist(["youtube.com"])
        self.assertNotIn("youtube.com", blocked)
        self.assertNotIn("googlevideo.com", blocked)
        self.assertNotIn("youtu.be", blocked)
        self.assertTrue(is_domain_allowed("googlevideo.com", "blacklist", ["youtube.com"]))
        self.assertTrue(is_domain_allowed("i.ytimg.com", "blacklist", ["youtube.com"]))
        self.assertFalse(is_domain_allowed("www.youtube.com", "blacklist", ["youtube.com"]))
        self.assertFalse(is_domain_allowed("youtu.be", "blacklist", ["youtube.com"]))

    def test_blacklist_youtube_com_all_blocks_cdn(self) -> None:
        blocked = effective_blacklist(["youtube.com.all"])
        self.assertIn("googlevideo.com", blocked)
        self.assertIn("youtu.be", blocked)
        self.assertNotIn("youtube.com.all", blocked)
        self.assertFalse(is_domain_allowed("googlevideo.com", "blacklist", ["youtube.com.all"]))
        self.assertFalse(is_domain_allowed("youtu.be", "blacklist", ["youtube.com.all"]))

    def test_blacklist_ignores_cursor_domains(self) -> None:
        blocked = effective_blacklist(["youtube.com.all", "cursor.com"])
        self.assertNotIn("cursor.com", blocked)

    def test_whitelist_allows_cursor_without_user_entry(self) -> None:
        self.assertTrue(is_domain_allowed("api.cursor.com", "whitelist", ["example.com"]))

    def test_whitelist_youtube_site_does_not_expand_to_short_links_or_cdn(self) -> None:
        merged = effective_allowlist(["youtube.com"])
        self.assertIn("youtube.com", merged)
        self.assertNotIn("youtu.be", merged)
        self.assertNotIn("ytimg.com", merged)
        self.assertFalse(is_domain_allowed("i.ytimg.com", "whitelist", ["youtube.com"]))
        self.assertTrue(is_domain_allowed("www.youtube.com", "whitelist", ["youtube.com"]))
        self.assertFalse(is_domain_allowed("youtu.be", "whitelist", ["youtube.com"]))

    def test_free_allows_youtube_navigation(self) -> None:
        for host in ("youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"):
            with self.subTest(host=host):
                self.assertTrue(is_domain_allowed(host, "free", []))

    def test_whitelist_youtube_com_all_includes_cdn(self) -> None:
        merged = effective_allowlist(["youtube.com.all"])
        self.assertIn("ytimg.com", merged)
        self.assertIn("googlevideo.com", merged)
        self.assertTrue(is_domain_allowed("i.ytimg.com", "whitelist", ["youtube.com.all"]))

    def test_builtin_domain(self) -> None:
        self.assertTrue(is_builtin_domain("www.cursor.com"))


if __name__ == "__main__":
    unittest.main()
