"""CLI regression tests for cache restoration and empty-project handling."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import langfix


class TestLangfixCli(unittest.TestCase):
    def run_cli(self, target, cache_file):
        output = io.StringIO()
        with patch.object(sys, "argv", ["langfix", str(target), "--json", "--cache-file", str(cache_file)]):
            with contextlib.redirect_stdout(output):
                langfix.main()
        return json.loads(output.getvalue())

    def test_cached_scan_restores_results_and_score(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "project"
            root.mkdir()
            (root / "sample.py").write_text('"""Documented module."""\n\ndef answer():\n    """Return the answer."""\n    return 42\n', encoding="utf-8")
            cache = Path(tmp) / "cache" / "langfix.json"

            first = self.run_cli(root, cache)
            second = self.run_cli(root, cache)

            self.assertEqual(first["status"], "completed")
            self.assertEqual(second["status"], "completed")
            self.assertEqual(first["files_scanned"], 1)
            self.assertEqual(second["files_scanned"], 1)
            self.assertEqual(first["average_score"], second["average_score"])
            self.assertTrue(second["files"][0]["cached"])

    def test_empty_project_is_skipped_not_failed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "empty"
            root.mkdir()
            result = self.run_cli(root, Path(tmp) / "cache.json")
            self.assertEqual(result["status"], "skipped")
            self.assertEqual(result["vibe"], "SKIPPED")
            self.assertIsNone(result["average_score"])
            self.assertEqual(result["files"], [])


if __name__ == "__main__":
    unittest.main()
