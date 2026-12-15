# SPDX-License-Identifier: Apache-2.0
"""Reject non-finite numbers that Python's JSON decoder silently accepts.

``NaN``/``Infinity``/``-Infinity`` are not JSON, and a literal such as
``1e999`` overflows to infinity; strict parsers (cosh) refuse both. Before
this guard ``--check`` called such a config OK and ``--merge`` rewrote the
invalid tokens into the settings file.
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "ai/setup-mcp/scripts/validate_mcp.py"
VALID = '{"mcpServers":{"docs":{"command":"new","timeout":30}}}'


def server_with_timeout(token: str) -> str:
    return '{"mcpServers":{"docs":{"command":"run","timeout":%s}}}' % token


class NonFiniteNumberTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.config = Path(temp.name) / "settings.json"

    def run_cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args, str(self.config)],
            capture_output=True,
            check=False,
            text=True,
            encoding="utf-8",
        )

    def assert_rejected(self, result: subprocess.CompletedProcess) -> None:
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("ERROR", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_check_rejects_nonfinite_constants(self) -> None:
        for token in ("NaN", "Infinity", "-Infinity"):
            with self.subTest(token=token):
                self.config.write_text(server_with_timeout(token), encoding="utf-8")
                result = self.run_cli("--check")
                self.assert_rejected(result)
                self.assertIn("non-finite", result.stderr)

    def test_check_rejects_overflowing_number_literal(self) -> None:
        self.config.write_text(server_with_timeout("1e999"), encoding="utf-8")
        result = self.run_cli("--check")
        self.assert_rejected(result)
        self.assertIn("finite", result.stderr)

    def test_merge_rejects_nonfinite_input_before_creating_file(self) -> None:
        for token in ("NaN", "-Infinity", "1e999"):
            with self.subTest(token=token):
                self.assert_rejected(
                    self.run_cli(server_with_timeout(token), "--merge")
                )
                self.assertFalse(self.config.exists())

    def test_merge_preserves_existing_nonfinite_file_and_backup(self) -> None:
        original = server_with_timeout("NaN")
        self.config.write_text(original, encoding="utf-8")
        backup = self.config.with_suffix(".json.bak")
        backup.write_bytes(b"previous backup")
        result = self.run_cli(VALID, "--merge")
        self.assert_rejected(result)
        self.assertIn(str(self.config), result.stderr)
        self.assertEqual(self.config.read_text(encoding="utf-8"), original)
        self.assertEqual(backup.read_bytes(), b"previous backup")

    def test_finite_numbers_still_merge_and_check(self) -> None:
        payload = (
            '{"mcpServers":{"docs":{"command":"run","timeout":1.5e3,'
            '"ratio":0.25,"retries":3}}}'
        )
        result = self.run_cli(payload, "--merge")
        self.assertEqual(result.returncode, 0, result.stderr)
        merged = json.loads(self.config.read_text(encoding="utf-8"))
        self.assertEqual(merged["mcpServers"]["docs"]["timeout"], 1500.0)
        self.assertEqual(self.run_cli("--check").returncode, 0)


if __name__ == "__main__":
    unittest.main()
