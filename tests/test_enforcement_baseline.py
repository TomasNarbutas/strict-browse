import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from strict_browse.common.allowlist import (
    effective_allowlist,
    effective_blacklist,
    is_domain_allowed,
    navigation_blocked_hosts,
)
from strict_browse.common.config import BrowseConfig, simple_block_config, youtube_whitelist_config
from strict_browse.enforcer import apply_engine, firefox_policy
from strict_browse.enforcer.extension_server import ExtensionHandler, _youtube_mode
from strict_browse.enforcer.firefox_policy import (
    website_filter_for_config,
)


class BaselineEnforcementTests(unittest.TestCase):
    def test_presets_select_filtered_or_zero_playback_without_full_dns_block(self) -> None:
        for preset, mode in ((simple_block_config, "simple"), (youtube_whitelist_config, "curation")):
            with self.subTest(preset=preset.__name__), tempfile.TemporaryDirectory() as tmp:
                config = preset()
                root = Path(tmp)
                rules_dir = root / "dnsmasq.d"
                rules_dir.mkdir()
                with patch.object(apply_engine, "DNSMASQ_DIR", rules_dir), patch.object(
                    apply_engine, "DNSMASQ_CONF", root / "dnsmasq.conf"
                ):
                    apply_engine.generate_dnsmasq_rules(config)
                lines = (rules_dir / "rules.conf").read_text().splitlines()
                self.assertEqual(_youtube_mode(config), mode)
                handler = ExtensionHandler.__new__(ExtensionHandler)
                handler.path = "/config"
                with patch("strict_browse.enforcer.extension_server._load_session_config", return_value=config), patch(
                    "strict_browse.enforcer.extension_server.load_allowlist", return_value={}
                ), patch.object(ExtensionHandler, "_send_json") as send:
                    handler.do_GET()
                    call = send.call_args
                    assert call is not None
                    self.assertEqual(json.loads(call.args[0])["youtube_mode"], mode)
                for host in ("youtube.com", "youtu.be", "googlevideo.com", "youtube-nocookie.com", "ytimg.com"):
                    self.assertNotIn(f"address=/{host}/0.0.0.0", lines)
                    self.assertNotIn(f"address=/{host}/::", lines)
                self.assertIn("address=/reddit.com/0.0.0.0", lines)
                result = website_filter_for_config(config)
                assert result is not None
                if config.youtube_curation:
                    self.assertEqual(result, {"Block": ["*://*/*"]})
                else:
                    self.assertIn("*://youtube.com/*", result["Block"])
                    self.assertIn("*://youtu.be/*", result["Block"])
                    self.assertIn("*://reddit.com/*", result["Block"])

    def test_policy_rewrite_retires_only_the_managed_addon(self) -> None:
        settings = {
            "strict-browse@local": {"installation_mode": "force_installed", "install_url": "https://example.com/signed.xpi"},
            "other@example.com": {"installation_mode": "blocked"},
        }
        for config in (simple_block_config(), youtube_whitelist_config(), BrowseConfig()):
            with self.subTest(config=config), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                path = root / "policies.json"
                path.write_text(json.dumps({"policies": {
                    "ExtensionSettings": settings, "3rdparty": {}, "Extensions": {}, "DisablePrivateBrowsing": True,
                }}))
                with patch.object(firefox_policy, "POLICY_DIRS", (root,)), patch.object(
                    firefox_policy, "STATE_DIR", root / "state"
                ):
                    firefox_policy.write_firefox_policies(config)
                policies = json.loads(path.read_text())["policies"]
                self.assertEqual(policies["ExtensionSettings"], {
                    "strict-browse@local": {"installation_mode": "blocked"},
                    "other@example.com": settings["other@example.com"],
                })
                self.assertEqual(policies["DNSOverHTTPS"], {"Enabled": False})
                if config.youtube_curation:
                    self.assertEqual(policies["WebsiteFilter"], {"Block": ["*://*/*"]})
                else:
                    blocked = policies["WebsiteFilter"]["Block"]
                    self.assertIn("*://pornhub.com/*", blocked)
                    self.assertEqual("*://reddit.com/*" in blocked, config.mode == "strict")
                    self.assertEqual("*://youtube.com/*" in blocked, config.mode == "strict")
                    self.assertEqual("*://youtu.be/*" in blocked, config.mode == "strict")
                self.assertTrue(policies["DisablePrivateBrowsing"])
                self.assertEqual(policies["3rdparty"], {})
                self.assertEqual(policies["Extensions"], {})

    def test_extension_config_and_check_enforce_the_same_baseline(self) -> None:
        # Given each mode and a whitelisted permanent block, without opening a socket.
        for mode, list_type in (("strict", "blacklist"), ("strict", "whitelist"), ("free", "whitelist")):
            config = BrowseConfig(mode, list_type, ["pornhub.com", "youtube.com"])
            handler = ExtensionHandler.__new__(ExtensionHandler)
            with patch("strict_browse.enforcer.extension_server._load_session_config", return_value=config), patch(
                "strict_browse.enforcer.extension_server.load_allowlist", return_value={}
            ), patch.object(
                ExtensionHandler, "_send_json"
            ) as send:
                # When the config route is handled.
                handler.path = "/config"
                handler.do_GET()
                call = send.call_args
                assert call is not None
                payload = json.loads(call.args[0])
                # Then navigation includes permanent blocks and only the active baseline.
                self.assertIn("pornhub.com", payload["navigation_blocked_hosts"])
                explicit_block = mode == "strict" and list_type == "blacklist"
                self.assertEqual("youtube.com" in payload["navigation_blocked_hosts"], explicit_block)
                self.assertEqual("youtu.be" in payload["navigation_blocked_hosts"], explicit_block)
                self.assertEqual("reddit.com" in payload["navigation_blocked_hosts"], mode == "strict")
                # When the permission route is handled, then permanent blocks still win.
                handler.path = "/check?host=pornhub.com"
                handler.do_GET()
                call = send.call_args
                assert call is not None
                self.assertFalse(json.loads(call.args[0])["allowed"])

    def test_blacklist_adds_custom_domains_to_baseline(self) -> None:
        # Given a custom list that omits the baseline.
        domains = ["example.com", "cursor.com", "youtube.com"]
        # When DNS and navigation hosts are computed.
        blocked = effective_blacklist(domains)
        navigation = navigation_blocked_hosts(domains, "blacklist")
        # Then baseline companions and custom entries are blocked, not YouTube CDNs.
        for host in ("example.com", "chess.com", "redd.it", "tiktokcdn.com"):
            self.assertIn(host, blocked)
            self.assertIn(host, navigation)
        self.assertNotIn("mail.google.com", blocked)
        self.assertNotIn("mail.google.com", navigation)
        self.assertNotIn("cursor.com", navigation)
        self.assertNotIn("youtube.com", blocked)
        self.assertIn("youtu.be", navigation)
        self.assertNotIn("googlevideo.com", navigation)

    def test_whitelist_cannot_override_baseline_with_subdomains_or_parents(self) -> None:
        # Given exact, descendant and ancestor whitelist bypass attempts.
        domains = ["pornhub.com", "www.tiktok.com", "reddit.com"]
        # When the effective exceptions are produced.
        allowed = effective_allowlist([*domains, "google.com", "youtube.com", "youtu.be", "example.com"])
        # Then only safe exceptions survive.
        for host in domains:
            self.assertNotIn(host, allowed)
        self.assertIn("google.com", allowed)
        self.assertIn("youtube.com", allowed)
        self.assertIn("youtu.be", allowed)
        self.assertIn("example.com", allowed)
        self.assertIn("cursor.com", allowed)

    def test_always_block_precedes_all_list_modes(self) -> None:
        # Given attempts to explicitly allow permanent blocked hosts.
        for list_type in ("whitelist", "blacklist", "free"):
            for host in ("pornhub.com", "WWW.TIKTOK.COM.", "tiktokcdn.com"):
                with self.subTest(list_type=list_type, host=host):
                    # When permission is checked, then permanent blocks win.
                    self.assertFalse(is_domain_allowed(host, list_type, [host]))
        self.assertTrue(is_domain_allowed("reddit.com", "free", []))
        self.assertFalse(is_domain_allowed("reddit.com", "blacklist", []))

    def test_dns_rules_pin_families_and_merge_blocks(self) -> None:
        # Given sandboxed output paths, never live DNS files.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rules_dir = root / "dnsmasq.d"
            rules_dir.mkdir()
            with patch.object(apply_engine, "DNSMASQ_DIR", rules_dir), patch.object(
                apply_engine, "DNSMASQ_CONF", root / "dnsmasq.conf"
            ):
                for mode, list_type in (("strict", "blacklist"), ("strict", "whitelist"), ("free", "whitelist")):
                    with self.subTest(mode=mode, list_type=list_type):
                        config = BrowseConfig(mode, list_type, ["example.com", "pornhub.com", "google.com"])
                        # When only the rule generator runs.
                        apply_engine.generate_dnsmasq_rules(config)
                        # Then no resolver fallback or whitelist bypass is emitted.
                        lines = (rules_dir / "rules.conf").read_text().splitlines()
                        self.assertEqual(
                            {line.rsplit("/", 1)[-1] for line in lines if line.startswith("server=")},
                            {"1.1.1.3", "1.0.0.3"},
                        )
                        self.assertIn("no-resolv", (root / "dnsmasq.conf").read_text())
                        scope = "example.com" if mode == "strict" and list_type == "whitelist" else "#"
                        for upstream in ("1.1.1.3", "1.0.0.3"):
                            self.assertIn(f"server=/{scope}/{upstream}", lines)
                            self.assertNotIn(f"server=/pornhub.com/{upstream}", lines)
                        for host in ("pornhub.com", "tiktok.com", "tiktokcdn.com"):
                            self.assertIn(f"address=/{host}/0.0.0.0", lines)
                            self.assertIn(f"address=/{host}/::", lines)
                        if mode == "strict":
                            self.assertIn("address=/reddit.com/0.0.0.0", lines)
                            self.assertNotIn("address=/mail.google.com/::", lines)

    def test_website_filter_baseline_and_always_block_precedence(self) -> None:
        # Given explicit bypass attempts in each mode.
        for mode, list_type in (("strict", "blacklist"), ("strict", "whitelist"), ("free", "whitelist")):
            with self.subTest(mode=mode, list_type=list_type):
                config = BrowseConfig(mode, list_type, ["pornhub.com", "tiktok.com", "reddit.com", "google.com"])
                # When enterprise policy is generated.
                result = website_filter_for_config(config)
                # Then no exception can reopen permanent or baseline blocks.
                assert result is not None
                for host in ("pornhub.com", "tiktok.com", "reddit.com"):
                    self.assertNotIn(f"*://{host}/*", result.get("Exceptions", []))
                if mode != "strict" or list_type == "blacklist":
                    self.assertIn("*://pornhub.com/*", result["Block"])
                if mode == "strict" and list_type == "whitelist":
                    self.assertEqual(result["Block"], ["*://*/*"])
                else:
                    self.assertNotIn("*://youtube.com/*", result["Block"])
                    self.assertNotIn("*://youtu.be/*", result["Block"])
                self.assertNotIn("*://youtube.com/*", result.get("Exceptions", []))
                self.assertNotIn("*://youtu.be/*", result.get("Exceptions", []))
                if mode == "strict" and list_type == "blacklist":
                    self.assertIn("*://chess.com/*", result["Block"])

    def test_full_youtube_block_cannot_be_overridden_by_embed_exceptions(self) -> None:
        # Given both navigation-only and full-block entries.
        config = BrowseConfig("strict", "blacklist", ["youtube.com", "youtube.com.all"])
        # When enterprise policy is generated.
        result = website_filter_for_config(config)
        # Then full blocking wins.
        assert result is not None
        self.assertNotIn("Exceptions", result)
        self.assertIn("*://youtube.com/*", result["Block"])
        self.assertIn("*://googlevideo.com/*", result["Block"])
        self.assertIn("googlevideo.com", effective_blacklist(config.domains))
        self.assertEqual(_youtube_mode(config), "blocked")

    def test_youtube_navigation_is_blocked_without_enterprise_exceptions(self) -> None:
        # Given a navigation-only YouTube entry.
        config = BrowseConfig("strict", "blacklist", ["youtube.com"])
        # When enterprise policy is generated.
        result = website_filter_for_config(config)
        # Then the site is blocked with no exception reopening it.
        assert result is not None
        self.assertIn("*://youtube.com/*", result["Block"])
        self.assertIn("*://youtu.be/*", result["Block"])
        self.assertNotIn("Exceptions", result)
