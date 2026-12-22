import subprocess
import sys
import unittest
from pathlib import Path


class CliTests(unittest.TestCase):
    def test_pause_is_rejected_and_unpause_help_is_available(self) -> None:
        cli = Path(__file__).resolve().parents[1] / "bin" / "strict-browse"

        pause = subprocess.run(
            [sys.executable, str(cli), "pause"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(pause.returncode, 2)
        self.assertIn("invalid choice: 'pause'", pause.stderr)

        unpause_help = subprocess.run(
            [sys.executable, str(cli), "unpause", "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(unpause_help.returncode, 0)


if __name__ == "__main__":
    unittest.main()
