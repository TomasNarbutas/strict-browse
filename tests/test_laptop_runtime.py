import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from strict_browse.common import paths
from strict_browse.common.config import simple_block_config, youtube_whitelist_config
from strict_browse.enforcer import api, daemon


class LaptopRuntimeTests(unittest.TestCase):
    def test_marker_controls_listener_start(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(paths, "INSTALL_DIR", Path(tmp)),
            patch.object(daemon, "RUN_DIR"),
            patch.object(daemon.os, "geteuid", return_value=0),
            patch.object(daemon, "read_config", return_value=simple_block_config()),
            patch.object(daemon.apply_engine, "apply_from_config"),
            patch.object(daemon, "start_extension_server") as start,
            patch.object(daemon.threading, "Thread") as thread,
            patch.object(daemon, "serve_api") as serve,
        ):
            for laptop in (False, True):
                with self.subTest(laptop=laptop):
                    if laptop:
                        (Path(tmp) / "laptop-profile").touch()
                    start.reset_mock()
                    serve.reset_mock()
                    self.assertEqual(paths.is_laptop_profile(), laptop)
                    self.assertEqual(daemon.main(), 0)
                    self.assertEqual(start.call_count, int(not laptop))
                    self.assertEqual(thread.call_args.kwargs["kwargs"], {"monitor_extension": not laptop})
                    serve.assert_called_once_with()

    def test_watchdog_only_checks_extension_in_full_profile(self):
        with (
            patch.object(daemon.apply_engine, "is_paused", return_value=False),
            patch.object(daemon.apply_engine, "dnsmasq_running", return_value=True),
            patch.object(daemon.apply_engine, "nftables_present", return_value=True),
            patch.object(daemon.apply_engine, "apply_from_config") as apply,
            patch.object(daemon, "read_config", return_value=simple_block_config()),
            patch.object(daemon, "extension_server_running", return_value=False) as running,
            patch.object(daemon.time, "sleep", side_effect=StopIteration),
        ):
            with self.assertRaises(StopIteration):
                daemon._watchdog_loop(monitor_extension=False)
            running.assert_not_called()
            apply.assert_not_called()
            with self.assertRaises(StopIteration):
                daemon._watchdog_loop()
            running.assert_called_once_with()
            apply.assert_called_once_with(lock=True)

    def test_watchdog_holds_api_lock_for_decision_and_reapply_but_not_sleep(self):
        apply_lock_states = []

        def while_locked(value=None):
            self.assertTrue(api._REQUEST_LOCK.locked())
            return value

        def stop_at_sleep(interval):
            self.assertFalse(api._REQUEST_LOCK.locked())
            raise StopIteration

        with (
            patch.object(daemon.apply_engine, "is_paused", side_effect=lambda: while_locked(False)),
            patch.object(daemon.apply_engine, "dnsmasq_running", side_effect=lambda: while_locked(True)),
            patch.object(daemon.apply_engine, "nftables_present", side_effect=lambda: while_locked(True)),
            patch.object(daemon, "read_config", side_effect=lambda: while_locked(simple_block_config())),
            patch.object(daemon, "extension_server_running", side_effect=lambda: while_locked(False)),
            patch.object(
                daemon.apply_engine, "apply_from_config",
                side_effect=lambda **_: apply_lock_states.append(api._REQUEST_LOCK.locked()),
            ) as apply,
            patch.object(daemon.time, "sleep", side_effect=stop_at_sleep),
        ):
            with self.assertRaises(StopIteration):
                daemon._watchdog_loop()
            apply.assert_called_once_with(lock=True)
            self.assertEqual(apply_lock_states, [True])

    def test_laptop_disables_only_youtube_requests(self):
        enforcer = api.EnforcerAPI()
        with (
            patch.object(api, "is_laptop_profile", return_value=True),
            patch.object(api, "validate_token"),
            patch.object(api, "token_is_lockdown_scoped", return_value=False),
            patch.object(api, "lockdown_state", return_value={"active": False}),
            patch.object(api, "read_config", return_value=simple_block_config()),
            patch.object(api, "consume_token"),
            patch.object(api.apply_engine, "apply_strict") as apply,
        ):
            for request in (
                {"cmd": "list_youtube_whitelist"},
                {"cmd": "remove_youtube_whitelist"},
                {"cmd": "apply_strict", "config": youtube_whitelist_config().to_dict()},
            ):
                result = enforcer.handle(request)
                self.assertFalse(result["ok"])
                self.assertIn("unavailable on the laptop profile", result["error"])
            apply.assert_not_called()
            self.assertTrue(enforcer.handle({"cmd": "apply_strict", "config": simple_block_config().to_dict()})["ok"])
            apply.assert_called_once()
