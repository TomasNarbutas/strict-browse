import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class InstallerProfilesTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.sandbox = Path(temp.name)
        self.checkout = self.sandbox / "checkout"
        self.checkout.mkdir()
        self.home = self.sandbox / "home"
        self.home.mkdir()
        self.installed = self.sandbox / "opt/strict-browse"
        self.cli = self.sandbox / "usr/local/bin/strict-browse"
        self.cli.parent.mkdir(parents=True)
        (self.sandbox / "etc/systemd/system").mkdir(parents=True)
        for directory in ("strict_browse", "bin", "systemd", "terminal"):
            shutil.copytree(ROOT / directory, self.checkout / directory)
        for script in ("install.sh", "uninstall.sh"):
            text = (ROOT / script).read_text()
            for path in ("/opt/", "/var/lib/", "/etc/", "/usr/local/bin/"):
                text = text.replace(path, f"{self.sandbox}{path}")
            (self.checkout / script).write_text(text.replace("${EUID}", "0"))

        stubs = self.sandbox / "stubs"
        stubs.mkdir()
        self.env = {
            **os.environ,
            "PATH": f"{stubs}:/usr/bin:/bin",
            "SUDO_USER": "sandbox",
            "SANDBOX": str(self.sandbox),
            "SKIP_DEPS": "1",
        }
        commands = {
            "getent": 'echo "sandbox:x:1000:1000::${SANDBOX}/home:/bin/bash"',
            "id": "echo 1000",
            "systemctl": r'''
if [[ "$1" == is-enabled ]]; then echo not-found; exit 1; fi
if [[ "$1" == restart ]]; then
    [[ -f "$SANDBOX/opt/strict-browse/laptop-profile" ]] && echo laptop || echo full
fi
''',
            "python3": r'''
input="$(cat)"
[[ "$input" == *'request("status")'* ]] || exit 90
[[ "${NOT_READY:-0}" == 0 ]]
''',
            "chattr": ":",
            "chown": ":",
            "sudo": 'shift 2; exec "$@"',
            "gio": ":",
        }
        for command, body in commands.items():
            path = stubs / command
            path.write_text(f"#!/bin/bash\n{body}\n")
            path.chmod(0o755)

    def install(self, *args, **env):
        return subprocess.run(
            ["bash", str(self.checkout / "install.sh"), *args],
            env={**self.env, **env},
            text=True,
            capture_output=True,
            timeout=10,
        )

    def test_full_to_laptop_keeps_core_shortcuts_and_user_mpv(self):
        self.cli.write_text("unrelated cli")
        user_mpv = self.home / ".local/bin/mpv"
        user_mpv.parent.mkdir(parents=True)
        user_mpv.write_text("user mpv")
        full = self.install()
        self.assertEqual(full.returncode, 0, full.stderr)
        self.assertIn("\nfull\n", full.stdout)
        self.assertIn("CLI shortcut", full.stderr)
        self.assertEqual(self.cli.read_text(), "unrelated cli")
        self.assertTrue((user_mpv.parent / "yts").is_file())
        self.assertTrue((self.home / "Desktop/Youtube whitelist.desktop").is_file())
        laptop = self.install("--laptop")
        self.assertEqual(laptop.returncode, 0, laptop.stderr)
        self.assertIn("\nlaptop\n", laptop.stdout)
        self.assertEqual((self.installed / "laptop-profile").read_bytes(), b"")
        self.assertFalse((self.installed / "terminal").exists())
        self.assertTrue((self.home / "Desktop/Strict Browse Gate.desktop").is_file())
        self.assertTrue((self.home / "Desktop/Lockdown.desktop").is_file())
        self.assertFalse((self.home / "Desktop/Youtube whitelist.desktop").exists())
        self.assertFalse((user_mpv.parent / "yts").exists())
        self.assertEqual(user_mpv.read_text(), "user mpv")

    def test_not_ready_fails_with_recovery_instructions(self):
        result = self.install("--laptop", NOT_READY="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("journalctl", result.stderr)
        self.assertIn("uninstall.sh", result.stderr)
        self.assertNotIn("Strict Browse v2 installed.", result.stdout)
