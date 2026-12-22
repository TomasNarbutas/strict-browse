import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from contextlib import ExitStack, contextmanager
from pathlib import Path
from unittest.mock import patch

from strict_browse.enforcer import apply_engine


ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def resolver_sandbox():
    with ExitStack() as stack:
        tmp_path = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        paths = {
            "ETC_RESOLV": tmp_path / "etc/resolv.conf",
            "RESOLVED_DROPIN": tmp_path / "etc/strict-browse.conf",
            "RESOLV_OVERRIDE": tmp_path / "run/strict-browse/resolv.conf",
            "RESOLVED_STUB": tmp_path / "run/resolved/stub-resolv.conf",
            "RESOLVED_UPSTREAM": tmp_path / "run/resolved/resolv.conf",
            "STATE_DIR": tmp_path / "state",
        }
        for path in paths.values():
            path.parent.mkdir(parents=True, exist_ok=True)
        paths["STATE_DIR"].mkdir()
        stack.enter_context(patch.multiple(apply_engine, **paths))
        stack.enter_context(patch.object(apply_engine, "_run"))
        yield paths


class ResolverLifecycleTests(unittest.TestCase):
    def test_restores_original_resolver_after_reboot(self):
        for symlink in (False, True):
            with self.subTest(symlink=symlink), resolver_sandbox() as resolver:
                etc = resolver["ETC_RESOLV"]
                original = etc.parent / "managed.conf" if symlink else etc
                original.write_text("nameserver 192.0.2.1\n")
                original.chmod(0o640)
                if symlink:
                    etc.symlink_to(original.name)
                before = etc.lstat()
                apply_engine._save_resolver()
                apply_engine._replace_resolver(target=resolver["RESOLV_OVERRIDE"])
                resolver["RESOLVED_DROPIN"].touch()
                shutil.rmtree(resolver["RESOLV_OVERRIDE"].parent)

                apply_engine.clear_resolved_override()

                self.assertEqual(etc.is_symlink(), symlink)
                if symlink:
                    self.assertEqual(os.readlink(etc), original.name)
                self.assertEqual(etc.read_text(), "nameserver 192.0.2.1\n")
                after = etc.lstat()
                self.assertEqual(
                    (after.st_uid, after.st_gid, stat.S_IMODE(after.st_mode)),
                    (before.st_uid, before.st_gid, stat.S_IMODE(before.st_mode)),
                )
                self.assertFalse(resolver["RESOLVED_DROPIN"].exists())

    def test_clear_does_not_replace_resolver_taken_over_by_another_manager(self):
        with resolver_sandbox() as resolver:
            etc = resolver["ETC_RESOLV"]
            etc.write_text("original")
            apply_engine._save_resolver()
            etc.unlink()
            etc.write_text("replacement")
            inode = etc.stat().st_ino
            resolver["RESOLV_OVERRIDE"].touch()
            resolver["RESOLVED_DROPIN"].touch()

            apply_engine.clear_resolved_override()

            self.assertEqual(etc.stat().st_ino, inode)
            self.assertEqual(etc.read_text(), "replacement")
            self.assertFalse(resolver["RESOLV_OVERRIDE"].exists())

    def test_missing_original_symlink_target_preserves_recovery_state(self):
        with resolver_sandbox() as resolver:
            etc = resolver["ETC_RESOLV"]
            managed = etc.parent / "managed.conf"
            managed.touch()
            etc.symlink_to(managed.name)
            apply_engine._save_resolver()
            managed.unlink()
            owned = resolver["RESOLV_OVERRIDE"]
            owned.touch()
            apply_engine._replace_resolver(target=owned)

            with self.assertRaisesRegex(RuntimeError, "Original resolver target"):
                apply_engine.clear_resolved_override()
            self.assertEqual(etc.resolve(strict=True), owned)
            self.assertTrue((resolver["STATE_DIR"] / "resolver-original/resolv.conf").is_symlink())

    def test_legacy_resolver_fallback_requires_real_target(self):
        for fallback_available in (True, False):
            with self.subTest(fallback_available=fallback_available), resolver_sandbox() as resolver:
                etc = resolver["ETC_RESOLV"]
                legacy = resolver["RESOLVED_STUB"]
                owned = resolver["RESOLV_OVERRIDE"]
                owned.touch()
                etc.symlink_to(owned)
                if fallback_available:
                    legacy.touch()
                    apply_engine.clear_resolved_override()
                    self.assertEqual(etc.resolve(strict=True), legacy)
                    self.assertFalse(owned.exists())
                else:
                    with self.assertRaisesRegex(RuntimeError, "legacy resolver"):
                        apply_engine.clear_resolved_override()
                    self.assertEqual(etc.resolve(strict=True), owned)


class UninstallLifecycleTests(unittest.TestCase):
    def test_teardown_only_deletes_owned_firewall_table(self):
        calls = []

        def run(command, check=True):
            calls.append(command)
            if command[0] in ("pkill", "pgrep"):
                return subprocess.CompletedProcess(command, 1)
            return subprocess.CompletedProcess(
                command, 0, stdout="table inet foreign\n" f"table {apply_engine.NFT_TABLE}\n"
            )

        with patch.object(apply_engine, "clear_resolved_override") as clear_resolver:
            with patch.object(apply_engine, "_run", side_effect=run):
                apply_engine.teardown()

        clear_resolver.assert_called_once_with()
        self.assertEqual(
            [command for command in calls if command[0] == "nft"],
            [["nft", "list", "tables"], ["nft", "delete", "table", *apply_engine.NFT_TABLE.split()]],
        )

    def test_uninstall_order_and_dnsmasq_restore(self):
        cases = [
            ("enabled\nyes\n", False, ["unmask dnsmasq.service", "start dnsmasq.service"]),
            ("disabled\nno\n", False, ["unmask dnsmasq.service"]),
            ("masked\nno\n", False, []),
            (None, False, []),
            ("enabled\nyes\n", True, []),
        ]
        for original, fail_policy, service_actions in cases:
            with self.subTest(original=original, fail_policy=fail_policy):
                with tempfile.TemporaryDirectory() as tmp:
                    result, events, removed = run_sandbox_uninstall(Path(tmp), original, fail_policy)
                self.assertEqual(events[:3], [
                    "disable --now strict-browse-enforcer.service",
                    "teardown",
                    "remove_firefox_policies",
                ])
                self.assertEqual(
                    [event for event in events if event.startswith(("unmask ", "start "))],
                    service_actions,
                )
                if fail_policy:
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertEqual(removed, (False, False))
                    self.assertNotIn("daemon-reload", events)
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(removed, (True, True))


def run_sandbox_uninstall(tmp_path, original, fail_policy):
    replacements = {
        "/opt/strict-browse": tmp_path / "opt",
        "/var/lib/strict-browse": tmp_path / "state",
        "/run/strict-browse": tmp_path / "run",
        "/usr/local/bin/strict-browse": tmp_path / "bin",
        "/etc/systemd/system/strict-browse-enforcer.service": tmp_path / "unit",
    }
    install, state = (replacements[p] for p in ("/opt/strict-browse", "/var/lib/strict-browse"))
    install.mkdir()
    state.mkdir()
    replacements["/etc/systemd/system/strict-browse-enforcer.service"].touch()
    if original is not None:
        (state / "dnsmasq-original").write_text(original)
    (install / "strict_browse/enforcer").mkdir(parents=True)
    for package in ("strict_browse", "strict_browse/enforcer"):
        (install / package / "__init__.py").touch()
    (install / "strict_browse/enforcer/apply_engine.py").write_text(
        'import os\nfrom pathlib import Path\n'
        'def teardown():\n'
        '    assert Path(os.environ["INSTALL"]).exists()\n'
        '    with open(os.environ["LOG"], "a") as log: print("teardown", file=log)\n'
    )
    (install / "strict_browse/enforcer/firefox_policy.py").write_text(
        'import os\nfrom pathlib import Path\n'
        'def remove_firefox_policies():\n'
        '    assert Path(os.environ["INSTALL"]).exists()\n'
        '    with open(os.environ["LOG"], "a") as log: print("remove_firefox_policies", file=log)\n'
        '    if os.environ["FAIL_POLICY"] == "1": raise RuntimeError("mock failure")\n'
    )
    script = (ROOT / "uninstall.sh").read_text().replace('"${EUID}"', '"0"')
    for original_path, sandbox_path in replacements.items():
        script = script.replace(original_path, str(sandbox_path))
    # Refuse to run if a host mutation target or a new external operation was
    # added to the script without updating this sandbox.
    for prefix in ("/etc/", "/usr/local/", "/var/", "/run/", "/opt/"):
        assert prefix not in script
    log = tmp_path / "log"
    mocks = """
systemctl() {
  printf '%s\\n' "$*" >> "$LOG"
  if [[ "$1" == is-enabled ]]; then echo masked; return 1; fi
}
chattr() { :; }
getent() { :; }
sudo() { return 99; }
"""
    mock_script = tmp_path / "uninstall.sh"
    mock_script.write_text(mocks + script)
    result = subprocess.run(
        ["bash", str(mock_script)],
        env=dict(os.environ, LOG=str(log), INSTALL=str(install), FAIL_POLICY=str(int(fail_policy))),
        capture_output=True, text=True,
    )
    if not log.exists():
        raise AssertionError(result.stderr)
    return result, log.read_text().splitlines(), (not install.exists(), not state.exists())
