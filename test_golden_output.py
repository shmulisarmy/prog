"""Golden-output tests: run whole programs and compare what they print against saved expectations.

Each golden/<name>.code is run through main.py and compared with golden/<name>.expected.
Only the program's own output is compared — what built-ins like :printEntireStack print, plus the
exit code — not the compiler's debug printing, which is free to change.

To add a case: write golden/<name>.code, check its output by hand, and save it as golden/<name>.expected
(the filtered output lines followed by "exit=<code>"). Run with UPDATE_GOLDEN=1 to rewrite every
.expected from the current output — only do that when you've checked the new output is right.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent
GOLDEN = REPO / "golden"

# Lines the running program prints: stack/heap dumps ([...]) and single numbers (printNumberOnStack).
PROGRAM_OUTPUT = re.compile(r"^\[.*\]$|^-?\d+$")


def runProgram(source: Path) -> str:
    """Run `source` through main.py (which reads ./main.code) and return its filtered output."""
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copy(source, Path(tmp) / "main.code")
        result = subprocess.run(
            [sys.executable, str(REPO / "main.py")],
            cwd=tmp, capture_output=True, text=True, timeout=60,
            env={**os.environ, "PYTHONPATH": str(REPO)},
        )
    lines = [line for line in result.stdout.splitlines() if PROGRAM_OUTPUT.match(line)]
    if result.returncode != 0:
        # keep the error's last line so a failing diff says what went wrong
        lines.append("stderr: " + (result.stderr.strip().splitlines() or [""])[-1])
    lines.append(f"exit={result.returncode}")
    return "\n".join(lines) + "\n"


class GoldenOutputTest(unittest.TestCase):
    def test_golden_programs(self):
        cases = sorted(GOLDEN.glob("*.code"))
        self.assertTrue(cases, f"no golden programs in {GOLDEN}")
        for source in cases:
            expectedFile = source.with_suffix(".expected")
            with self.subTest(program=source.name):
                actual = runProgram(source)
                if os.environ.get("UPDATE_GOLDEN"):
                    expectedFile.write_text(actual)
                    continue
                self.assertEqual(expectedFile.read_text(), actual)


if __name__ == "__main__":
    unittest.main()
