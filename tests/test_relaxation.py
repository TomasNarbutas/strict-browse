import tempfile
import unittest
from dataclasses import replace
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from strict_browse.common.config import BrowseConfig, simple_block_config, youtube_whitelist_config
from strict_browse.enforcer import api, session


class RelaxationTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.current = BrowseConfig("strict", "blacklist", ["youtube.com", "reddit.com"])
        patches = {
            "strict_browse.enforcer.session.RUN_DIR": Path(tmp.name),
            "strict_browse.enforcer.session.TOKEN_FILE": Path(tmp.name) / "gate.token",
        }
        for target, value in patches.items():
            p = patch(target, value)
            p.start()
            self.addCleanup(p.stop)
        self.clock = self.mock("time.monotonic", return_value=100)
        self.mock("strict_browse.enforcer.session.gate_used_marker", return_value=Path(tmp.name) / "used")
        self.mock("strict_browse.enforcer.api.read_config", side_effect=lambda: self.current)
        self.mock("strict_browse.common.config.read_config", side_effect=lambda: self.current)
        self.mock("strict_browse.common.lockdown.lockdown_state", return_value={"active": False})
        self.lockdown = self.mock("strict_browse.enforcer.api.lockdown_state", return_value={"active": False})
        self.free = self.mock("strict_browse.enforcer.api.apply_engine.apply_free")
        self.strict = self.mock("strict_browse.enforcer.api.apply_engine.apply_strict")
        self.token = session.open_gate()

    def mock(self, target, **kwargs):
        p = patch(target, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def apply(self, config=None):
        request = {"cmd": "apply_free", "token": self.token}
        if config is not None:
            request.update(cmd="apply_strict", config=config.to_dict())
        return api.EnforcerAPI().handle(request)

    def test_weakening_waits_without_consuming_or_applying(self):
        weaker = BrowseConfig("strict", "blacklist", ["youtube.com"])
        self.assertEqual(self.apply(weaker), {"ok": False, "error": "retry_after:60"})
        self.strict.assert_not_called()
        session.validate_token(self.token)
        self.clock.return_value = 160
        self.assertTrue(self.apply(weaker)["ok"])
        self.assertFalse(self.apply(weaker)["ok"])

    def test_identical_and_tightening_are_immediate(self):
        self.assertTrue(self.apply(self.current)["ok"])
        self.token = session.open_gate()
        stronger = BrowseConfig("strict", "blacklist", self.current.domains + ["x.com"])
        self.assertTrue(self.apply(stronger)["ok"])

    def test_free_always_waits(self):
        self.assertEqual(self.apply()["error"], "retry_after:60")
        self.free.assert_not_called()

    def test_leaving_curation_waits_even_without_enabling_playback(self):
        self.current = youtube_whitelist_config()
        self.assertEqual(self.apply(replace(self.current, youtube_curation=False)),
                         {"ok": False, "error": "retry_after:60"})
        self.strict.assert_not_called()
        session.validate_token(self.token)

    def test_enabling_playback_waits_in_curation(self):
        self.current = youtube_whitelist_config()
        self.assertEqual(self.apply(replace(self.current, youtube_playback=True)),
                         {"ok": False, "error": "retry_after:60"})
        self.strict.assert_not_called()

    def test_entering_curation_from_simple_is_immediate(self):
        self.current = simple_block_config()
        self.assertTrue(self.apply(youtube_whitelist_config())["ok"])

    def test_curation_cannot_hide_removed_dns_blocks(self):
        self.current = simple_block_config()
        self.current.domains.append("example.com")
        self.assertEqual(self.apply(youtube_whitelist_config())["error"], "retry_after:60")

    def test_flag_relaxations_also_wait_from_free(self):
        for previous, requested in (
            (BrowseConfig(youtube_curation=True), BrowseConfig(mode="strict")),
            (BrowseConfig(youtube_playback=False), BrowseConfig(mode="strict")),
        ):
            self.assertTrue(api.requires_relaxation(previous, requested))

    def test_unchecking_each_protection_waits(self):
        for flag in ("youtube_protection", "family_dns"):
            with self.subTest(flag=flag):
                payload = self.current.to_dict()
                payload[flag] = False
                response = api.EnforcerAPI().handle({
                    "cmd": "apply_strict", "token": self.token, "config": payload,
                })
                self.assertEqual(response, {"ok": False, "error": "retry_after:60"})
        self.strict.assert_not_called()

    def test_identical_disabled_protections_do_not_restart_delay(self):
        self.current.youtube_protection = False
        self.current.family_dns = False
        self.assertTrue(self.apply(self.current)["ok"])

    def test_non_boolean_protection_is_rejected_without_consuming(self):
        payload = self.current.to_dict()
        payload["youtube_protection"] = "false"
        response = api.EnforcerAPI().handle({
            "cmd": "apply_strict", "token": self.token, "config": payload,
        })
        self.assertFalse(response["ok"])
        self.strict.assert_not_called()
        session.validate_token(self.token)

    def test_final_fractional_second_still_waits(self):
        self.clock.return_value = 159.9
        self.assertEqual(self.apply()["error"], "retry_after:1")
        self.free.assert_not_called()

    def test_missing_timestamp_fails_closed(self):
        session.TOKEN_FILE.with_name("token_created_at").unlink()
        self.clock.return_value = 200
        self.assertFalse(self.apply()["ok"])
        self.free.assert_not_called()

    def test_successful_free_preserves_once_per_login(self):
        self.clock.return_value = 160
        self.assertTrue(self.apply()["ok"])
        self.current = BrowseConfig()
        self.assertTrue(session.gate_already_used())
        with self.assertRaises(session.GateError):
            session.open_gate()

    def test_new_token_cannot_reuse_elapsed_deadline(self):
        self.clock.return_value = 160
        self.token = session.open_gate()
        self.assertEqual(self.apply()["error"], "retry_after:60")

    def test_current_config_is_recompared_at_retry(self):
        self.current.domains.append("x.com")
        requested = BrowseConfig("strict", "blacklist", ["youtube.com", "reddit.com"])
        self.assertEqual(self.apply(requested)["error"], "retry_after:60")

    def test_replacement_cannot_hide_removed_protection(self):
        replacement = BrowseConfig("strict", "blacklist", ["youtube.com", "x.com"])
        self.assertEqual(self.apply(replacement)["error"], "retry_after:60")

    def test_whitelist_narrowing_is_immediate_but_expansion_waits(self):
        self.current = BrowseConfig("strict", "whitelist", ["example.com", "example.org"])
        self.assertEqual(self.apply(BrowseConfig("strict", "whitelist", ["other.com"]))["error"], "retry_after:60")
        self.assertTrue(self.apply(BrowseConfig("strict", "whitelist", ["example.com"]))["ok"])

    def test_whitelist_to_blacklist_waits(self):
        self.current = BrowseConfig("strict", "whitelist", ["example.com"])
        self.assertEqual(self.apply(BrowseConfig("strict", "blacklist", ["youtube.com"]))["error"], "retry_after:60")

    def test_lockdown_and_scoped_tokens_never_relax(self):
        self.clock.return_value = 200
        self.lockdown.return_value = {"active": True}
        self.assertEqual(self.apply()["error"], "lockdown is active")
        self.lockdown.return_value = {"active": False}
        self.token = session.open_gate(force=True)
        self.clock.return_value = 300
        self.assertEqual(self.apply()["error"], "lockdown shortcut cannot change mode")
        self.free.assert_not_called()

    def test_concurrent_instances_consume_token_once(self):
        self.clock.return_value = 160
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: self.apply(), range(2)))
        self.assertEqual(sum(response["ok"] for response in responses), 1)
        self.free.assert_called_once()

    def test_lockdown_empty_whitelist_is_instant(self):
        from datetime import datetime, timedelta
        write = self.mock("strict_browse.enforcer.api.write_lockdown")
        response = api.EnforcerAPI().handle({
            "cmd": "apply_lockdown", "token": self.token,
            "until": (datetime.now() + timedelta(hours=1)).isoformat(),
        })
        self.assertTrue(response["ok"])
        write.assert_called_once()
        self.strict.assert_called_once_with(BrowseConfig("strict", "whitelist", []))
