import unittest

from strict_browse.common.allowlist import (
    effective_allowlist,
    effective_blacklist,
    is_builtin_domain,
    is_domain_allowed,
)
from strict_browse.common.domains import normalize_domain, normalize_domain_list


class NormalizeDomainTests(unittest.TestCase):
    def test_strips_scheme_and_path(self) -> None:
        self.assertEqual(normalize_domain("https://google.com/path"), "google.com")

    def test_strips_www(self) -> None:
        self.assertEqual(normalize_domain("www.google.com"), "google.com")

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

    def test_blacklist_ignores_cursor_domains(self) -> None:
        blocked = effective_blacklist(["youtube.com", "cursor.com"])
        self.assertIn("youtube.com", blocked)
        self.assertIn("youtu.be", blocked)
        self.assertIn("googlevideo.com", blocked)
        self.assertNotIn("cursor.com", blocked)

    def test_blacklist_blocks_youtube_cdn(self) -> None:
        self.assertFalse(is_domain_allowed("googlevideo.com", "blacklist", ["youtube.com"]))
        self.assertFalse(is_domain_allowed("youtu.be", "blacklist", ["youtube.com"]))

    def test_whitelist_allows_cursor_without_user_entry(self) -> None:
        self.assertTrue(is_domain_allowed("api.cursor.com", "whitelist", ["example.com"]))

    def test_whitelist_youtube_includes_cdn(self) -> None:
        merged = effective_allowlist(["youtube.com"])
        self.assertIn("ytimg.com", merged)
        self.assertIn("googlevideo.com", merged)
        self.assertTrue(is_domain_allowed("i.ytimg.com", "whitelist", ["youtube.com"]))
        self.assertTrue(is_domain_allowed("rr1---sn.googlevideo.com", "whitelist", ["youtube.com"]))

    def test_builtin_domain(self) -> None:
        self.assertTrue(is_builtin_domain("www.cursor.com"))


if __name__ == "__main__":
    unittest.main()
