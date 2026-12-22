import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile


class ExtensionXpiTests(unittest.TestCase):
    def test_runtime_archive_when_built_from_copied_sources(self) -> None:
        # Given an installed-style copy, including tests and documentation.
        source = Path(__file__).resolve().parents[1] / "firefox-extension"
        runtime = [
            "manifest.json", "background.js", "content.js", "content.css",
            "youtube.js", "playback.js", "youtube-content.js",
        ]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            copied = root / "firefox-extension"
            shutil.copytree(source, copied)
            output = root / "strict-browse.xpi"
            command = [sys.executable, str(copied / "build.py"), str(output)]

            # When built twice with different source timestamps and permissions.
            subprocess.run(command, cwd=root, check=True)
            first = output.read_bytes()
            for name in runtime:
                os.utime(copied / name, (1700000000, 1700000000))
                (copied / name).chmod(0o600)
            subprocess.run(command, cwd=root, check=True)

            # Then bytes are reproducible and only unmodified runtime files ship.
            self.assertEqual(first, output.read_bytes())
            with ZipFile(output) as archive:
                self.assertEqual(archive.namelist(), runtime)
                self.assertIsNone(archive.testzip())
                for name in runtime:
                    self.assertEqual(archive.read(name), (source / name).read_bytes())
                manifest = json.loads(archive.read("manifest.json"))
                self.assertEqual(manifest["manifest_version"], 2)
                self.assertEqual(
                    manifest["browser_specific_settings"]["gecko"]["id"],
                    "strict-browse@local",
                )


if __name__ == "__main__":
    unittest.main()
