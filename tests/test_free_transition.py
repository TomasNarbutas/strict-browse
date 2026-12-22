import json
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from strict_browse.common import config
from strict_browse.enforcer import api, apply_engine, firefox_policy


class FreeTransitionTests(unittest.TestCase):
    def setUp(self) -> None:
        sandbox = ExitStack()
        self.addCleanup(sandbox.close)
        root = Path(sandbox.enter_context(tempfile.TemporaryDirectory()))
        state = root / "state"
        runtime = root / "run"
        self.rules = runtime / "dnsmasq.d" / "rules.conf"
        self.policy_dirs = (root / "distribution", root / "policies")
        for module, settings in (
            (config, {"CONFIG_FILE": state / "config.json", "SESSION_FILE": runtime / "session.json"}),
            (apply_engine, {"STATE_DIR": state, "RUN_DIR": runtime,
                            "DNSMASQ_DIR": self.rules.parent, "DNSMASQ_CONF": runtime / "dnsmasq.conf",
                            "LOCK_FILE": runtime / "locked"}),
            (firefox_policy, {"STATE_DIR": state, "POLICY_DIRS": self.policy_dirs,
                              "PAUSE_FILE": runtime / "paused"}),
        ):
            sandbox.enter_context(patch.multiple(module, **settings))

        sandbox.enter_context(patch.object(config, "_chattr_immutable"))
        for name in ("apply_resolved_override", "start_dnsmasq", "apply_nftables", "clear_gate_used"):
            sandbox.enter_context(patch.object(apply_engine, name))
        sandbox.enter_context(patch.multiple(api, validate_token=lambda token: None,
                                             token_is_lockdown_scoped=lambda token: False,
                                             lockdown_state=lambda: {"active": False},
                                             relaxation_remaining=lambda: 0,
                                             mark_gate_used=lambda: None,
                                             consume_token=lambda: None))

        strict = config.BrowseConfig("strict", "blacklist", ["youtube.com.all"])
        config.write_config(strict)
        # Production writes these as root; keep the sandbox writable as a regular user.
        config.CONFIG_FILE.chmod(0o644)
        config.SESSION_FILE.chmod(0o644)
        apply_engine.ensure_dirs()
        apply_engine.generate_dnsmasq_rules(strict)
        firefox_policy.write_firefox_policies(strict)
        self.enforcer = api.EnforcerAPI()

    def test_free_gate_replaces_both_youtube_block_sources(self) -> None:
        self.assertIn("address=/youtube.com/", self.rules.read_text())
        self.assertIn("*://youtube.com/*", self._blocked(self.policy_dirs[0]))

        result = self.enforcer.handle({"cmd": "apply_free", "token": "test-token"})

        self.assertTrue(result["ok"], result)
        self.assertEqual(self.enforcer.handle({"cmd": "status"})["config"]["mode"], "free")
        self.assertEqual(json.loads(config.SESSION_FILE.read_text())["mode"], "free")
        rules = self.rules.read_text()
        self.assertNotIn("address=/youtube.com/", rules)
        self.assertNotIn("address=/googlevideo.com/", rules)
        self.assertIn("address=/tiktok.com/", rules)
        for directory in self.policy_dirs:
            blocked = self._blocked(directory)
            self.assertNotIn("*://*/*", blocked)
            self.assertFalse(any("youtube.com" in pattern or "youtu.be" in pattern for pattern in blocked))
            self.assertIn("*://tiktok.com/*", blocked)

    def test_failed_firefox_update_does_not_report_free(self) -> None:
        with patch.object(apply_engine, "write_firefox_policies", side_effect=OSError("cannot write policy")):
            result = self.enforcer.handle({"cmd": "apply_free", "token": "test-token"})

        self.assertEqual(result, {"ok": False, "error": "cannot write policy"})
        self.assertEqual(self.enforcer.handle({"cmd": "status"})["config"]["mode"], "strict")
        self.assertEqual(json.loads(config.SESSION_FILE.read_text())["mode"], "strict")

    @staticmethod
    def _blocked(directory: Path) -> list[str]:
        data = json.loads((directory / "policies.json").read_text())
        return data["policies"]["WebsiteFilter"]["Block"]
