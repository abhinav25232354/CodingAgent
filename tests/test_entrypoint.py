from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
MAIN_SCRIPT = REPOSITORY_ROOT / "main.py"


class EntryPointTests(unittest.TestCase):
    def _run_main(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(MAIN_SCRIPT), *arguments],
            cwd=REPOSITORY_ROOT,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )

    def test_version_and_help_work_without_starting_the_repl(self) -> None:
        version = self._run_main("--version")
        help_result = self._run_main("--help")

        self.assertEqual(version.returncode, 0, version.stderr)
        self.assertIn("DexCode ", version.stdout)
        self.assertEqual(help_result.returncode, 0, help_result.stderr)
        self.assertIn("--doctor", help_result.stdout)

    def test_importing_main_does_not_start_the_application(self) -> None:
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                "import main; print('imported')",
            ],
            cwd=REPOSITORY_ROOT,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "imported\n")


if __name__ == "__main__":
    unittest.main()
