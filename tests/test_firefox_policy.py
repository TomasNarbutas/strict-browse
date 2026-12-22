import json
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from strict_browse.common.config import BrowseConfig, simple_block_config, youtube_whitelist_config
from strict_browse.enforcer import firefox_policy


class FirefoxPolicyTests(unittest.TestCase):
    def setUp(self) -> None:
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        root = Path(sandbox.name)
        self.state = root / "state"
        self.pause_file = root / "paused"
        self.policy_dirs = (root / "distribution", root / "policies")
        self.paths = [directory / "policies.json" for directory in self.policy_dirs]
        for name, value in (
            ("STATE_DIR", self.state), ("PAUSE_FILE", self.pause_file), ("POLICY_DIRS", self.policy_dirs),
        ):
            patcher = patch.object(firefox_policy, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def seed(self, path: Path, payload: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload))

    def test_whitelist_keeps_youtube_exceptions_but_filters_permanent_blocks(self) -> None:
        config = BrowseConfig("strict", "whitelist", ["youtube.com", "youtu.be", "pornhub.com", "tiktok.com"])
        result = firefox_policy.website_filter_for_config(config)
        assert result is not None
        self.assertEqual(result["Block"], ["*://*/*"])
        for host in ("youtube.com", "youtu.be"):
            self.assertIn(f"*://{host}/*", result["Exceptions"])
            self.assertIn(f"*://*.{host}/*", result["Exceptions"])
        for host in ("pornhub.com", "tiktok.com"):
            self.assertNotIn(f"*://{host}/*", result["Exceptions"])

    def test_strict_and_curation_can_each_transition_to_free(self) -> None:
        self.state.mkdir()
        url_file = self.state / "extension_xpi_url"
        url = "https://downloads.example/strict-browse-1.1.0-signed.xpi\n"
        url_file.write_text(url)
        for config in (simple_block_config(), youtube_whitelist_config()):
            with self.subTest(config=config):
                firefox_policy.write_firefox_policies(config)
                for path in self.paths:
                    strict = json.loads(path.read_text())["policies"]["WebsiteFilter"]
                    if config.youtube_curation:
                        self.assertEqual(strict, {"Block": ["*://*/*"]})
                    else:
                        self.assertIn("*://youtube.com/*", strict["Block"])
                firefox_policy.write_firefox_policies(BrowseConfig())
                for path in self.paths:
                    policies = json.loads(path.read_text())["policies"]
                    self.assertEqual(set(policies), {"DNSOverHTTPS", "WebsiteFilter", "ExtensionSettings"})
                    self.assertEqual(policies["ExtensionSettings"], {
                        "strict-browse@local": {"installation_mode": "blocked"},
                    })
                    blocked = policies["WebsiteFilter"]["Block"]
                    for pattern in ("*://*/*", "*://youtube.com/*", "*://*.youtube.com/*", "*://youtu.be/*"):
                        self.assertNotIn(pattern, blocked)
                    self.assertIn("*://pornhub.com/*", blocked)
        self.assertEqual(url_file.read_text(), url)

    def test_retires_only_exact_addon_entries_on_write_and_uninstall(self) -> None:
        owned = "strict-browse@local"
        other = "strict-browse@local.example"
        signed = "https://downloads.example/owned.xpi"
        foreign = "file:///tmp/firefox-extension.xpi"
        prefs = {"toolkit.legacyUserProfileCustomizations.stylesheets": True, "browser.example": False}
        legacy = {"metadata": {"source": "admin"}, "policies": {
            "ExtensionSettings": {
                "*": {"installation_mode": "blocked"},
                owned: {"installation_mode": "force_installed", "install_url": signed},
                other: {"installation_mode": "allowed"},
            },
            "Extensions": {
                "Install": [
                    signed, "file:///opt/strict-browse/firefox-extension.xpi",
                    "file:///opt/strict-browse/strict-browse.xpi", "/opt/strict-browse/firefox-extension.xpi",
                    foreign,
                ],
                "Locked": [owned, other],
                "Uninstall": [owned, other],
            },
            "3rdparty": {"Extensions": {owned: {"legacy": True}, other: {"other": True}}, "custom": True},
            "Preferences": prefs,
            "DisablePrivateBrowsing": True,
        }}
        cleaned = {"metadata": legacy["metadata"], "policies": {
            "ExtensionSettings": {key: legacy["policies"]["ExtensionSettings"][key] for key in ("*", other)},
            "Extensions": {"Install": [foreign], "Locked": [other], "Uninstall": [other]},
            "3rdparty": {"Extensions": {other: {"other": True}}, "custom": True},
            "Preferences": prefs,
            "DisablePrivateBrowsing": True,
        }}
        for path in self.paths:
            self.seed(path, legacy)
        firefox_policy.write_firefox_policies(BrowseConfig())
        payload = firefox_policy.build_policies(BrowseConfig())
        for path in self.paths:
            self.assertEqual(json.loads(path.read_text()), {
                **cleaned, "policies": {
                    **cleaned["policies"], **payload["policies"],
                    "ExtensionSettings": {
                        **cleaned["policies"]["ExtensionSettings"], owned: {"installation_mode": "blocked"},
                    },
                },
            })
        # Also clean old entries on an uninstall that has never been through a new install.
        self.seed(self.paths[1], legacy)
        firefox_policy.remove_firefox_policies()
        for path in self.paths:
            self.assertEqual(json.loads(path.read_text()), cleaned)

    def test_recovers_admin_filters_after_mode_changes_pause_and_uninstall(self) -> None:
        snapshots = []
        for i, path in enumerate(self.paths):
            payload = {"metadata": i, "policies": {
                "WebsiteFilter": {"Block": [f"*://blocked-{i}.example/*"], "Exceptions": ["*://keep.example/*"]},
                "DNSOverHTTPS": {"Enabled": bool(i), "Locked": True, "ProviderURL": "https://doh.example/"},
                "Preferences": {"toolkit.legacyUserProfileCustomizations.stylesheets": {"Value": False}},
            }}
            self.seed(path, payload)
            path.chmod(0o640)
            snapshots.append(payload)

        for config in (youtube_whitelist_config(), BrowseConfig()):
            firefox_policy.write_firefox_policies(config)
            for path in self.paths:
                self.assertEqual(json.loads(path.read_text())["policies"]["WebsiteFilter"],
                                 firefox_policy.website_filter_for_config(config))
        self.pause_file.touch()
        firefox_policy.write_firefox_policies(BrowseConfig())
        for path, snapshot in zip(self.paths, snapshots):
            policies = json.loads(path.read_text())["policies"]
            self.assertEqual(policies["WebsiteFilter"], snapshot["policies"]["WebsiteFilter"])
            self.assertEqual(policies["DNSOverHTTPS"], {"Enabled": False})
        firefox_policy.remove_firefox_policies()
        firefox_policy.remove_firefox_policies()
        for path, snapshot in zip(self.paths, snapshots):
            self.assertEqual(json.loads(path.read_text()), snapshot)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o640)

    def test_preserves_admin_edits_made_after_install(self) -> None:
        replacement = {"Block": ["*://new-admin.example/*"]}
        firefox_policy.write_firefox_policies(youtube_whitelist_config())
        for path in self.paths:
            payload = json.loads(path.read_text())
            payload["policies"]["WebsiteFilter"] = replacement
            del payload["policies"]["DNSOverHTTPS"]
            self.seed(path, payload)
        # Capture a later admin edit on the next mode switch in one policy
        # file, and detect it directly on uninstall in the other.
        with patch.object(firefox_policy, "POLICY_DIRS", self.policy_dirs[:1]):
            firefox_policy.write_firefox_policies(BrowseConfig())
        firefox_policy.remove_firefox_policies()
        for path in self.paths:
            self.assertEqual(json.loads(path.read_text()), {"policies": {"WebsiteFilter": replacement}})

    def test_uninstall_preserves_empty_preexisting_file_and_removes_created_file(self) -> None:
        self.seed(self.paths[0], {})
        firefox_policy.write_firefox_policies(BrowseConfig())
        self.assertEqual(stat.S_IMODE(self.paths[1].stat().st_mode), 0o644)
        for path in (self.state / "firefox-policy").iterdir():
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        firefox_policy.remove_firefox_policies()
        self.assertEqual(json.loads(self.paths[0].read_text()), {})
        self.assertFalse(self.paths[1].exists())
        self.assertEqual(list((self.state / "firefox-policy").iterdir()), [])

    def test_untracked_legacy_filters_are_not_guessed_on_uninstall(self) -> None:
        payload = {"policies": {
            "DNSOverHTTPS": {"Enabled": False}, "WebsiteFilter": {"Block": ["*://*/*"]},
            "Extensions": {"Install": ["file:///opt/strict-browse/firefox-extension.xpi"]},
        }}
        self.seed(self.paths[0], payload)
        firefox_policy.remove_firefox_policies()
        del payload["policies"]["Extensions"]
        self.assertEqual(json.loads(self.paths[0].read_text()), payload)
        self.assertFalse(self.paths[1].exists())

    def test_malformed_admin_json_is_not_rewritten_on_install_or_uninstall(self) -> None:
        self.seed(self.paths[0], {"policies": {"ExtensionSettings": {"strict-browse@local": {}}}})
        original = self.paths[0].read_bytes()
        self.paths[1].parent.mkdir()
        for raw in ("{", "[]", '{"policies": null}', '{"policies": {}, "policies": {}}'):
            with self.subTest(raw=raw):
                self.paths[1].write_text(raw)
                for action in (lambda: firefox_policy.write_firefox_policies(BrowseConfig()),
                               firefox_policy.remove_firefox_policies):
                    with self.assertRaisesRegex(ValueError, "policies.json"):
                        action()
                    self.assertEqual(self.paths[0].read_bytes(), original)
                    self.assertEqual(self.paths[1].read_text(), raw)
                    self.assertFalse(self.state.exists())

    def test_failed_replace_leaves_original_file_and_retry_keeps_baseline(self) -> None:
        payload = {"policies": {"WebsiteFilter": {"Block": ["*://admin.example/*"]}}}
        path = self.paths[0]
        self.seed(path, payload)
        original = path.read_bytes()
        replace = Path.replace

        def fail_policy_write(source: Path, target: Path) -> Path:
            if target == path:
                raise OSError("test failure")
            return replace(source, target)

        with patch.object(Path, "replace", fail_policy_write), self.assertRaisesRegex(OSError, "test failure"):
            firefox_policy.write_firefox_policies(youtube_whitelist_config())
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(list(path.parent.iterdir()), [path])
        firefox_policy.write_firefox_policies(BrowseConfig())
        firefox_policy.remove_firefox_policies()
        self.assertEqual(json.loads(path.read_text()), payload)
