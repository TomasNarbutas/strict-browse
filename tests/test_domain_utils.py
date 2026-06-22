import unittest

from gate.domain_utils import (
    domain_matches,
    is_domain_allowed,
    normalize_domain,
    normalize_domain_list,
)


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


class DomainMatchTests(unittest.TestCase):
    def test_subdomain_match(self) -> None:
        self.assertTrue(domain_matches("gemini.google.com", "google.com"))
        self.assertTrue(domain_matches("google.com", "google.com"))
        self.assertFalse(domain_matches("evilgoogle.com", "google.com"))

    def test_whitelist_allowed(self) -> None:
        domains = ["google.com"]
        self.assertTrue(is_domain_allowed("gemini.google.com", "whitelist", domains))
        self.assertFalse(is_domain_allowed("reddit.com", "whitelist", domains))

    def test_blacklist_allowed(self) -> None:
        domains = ["reddit.com"]
        self.assertFalse(is_domain_allowed("www.reddit.com", "blacklist", domains))
        self.assertTrue(is_domain_allowed("google.com", "blacklist", domains))


if __name__ == "__main__":
    unittest.main()
