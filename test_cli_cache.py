"""CLI regression tests for cache restoration, reporting, and repo hygiene."""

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

REPO_ROOT = Path(__file__).resolve().parent


class TestLangfixCli(unittest.TestCase):
    """Regression tests covering LangFix CLI cache, SARIF, and hygiene guarantees."""

    def run_cli(self, target: Path, cache_file: Path) -> dict:
        """Run langfix in --json mode against target and return parsed output."""
        output = io.StringIO()
        argv = ["langfix", str(target), "--json", "--cache-file", str(cache_file)]
        with patch.object(sys, "argv", argv), contextlib.redirect_stdout(output):
            langfix.main()
        return json.loads(output.getvalue())

    def test_cached_scan_restores_results_and_score(self):
        """Restore cached results and keep project score stable across repeated runs."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "project"
            root.mkdir()
            (root / "sample.py").write_text(
                '"""Documented module."""\n\n\ndef answer():\n'
                '    """Return the answer."""\n    return 42\n',
                encoding="utf-8",
            )
            cache = Path(tmp) / "cache" / "langfix.json"

            first = self.run_cli(root, cache)
            second = self.run_cli(root, cache)

            self.assertEqual(first["status"], "completed")
            self.assertEqual(second["status"], "completed")
            self.assertEqual(first["files_scanned"], 1)
            self.assertEqual(second["files_scanned"], 1)
            self.assertEqual(first["average_score"], second["average_score"])
            self.assertTrue(second["files"][0]["cached"])

    def test_modified_file_invalidates_cache_entry(self):
        """Re-scan a file when its content hash changes instead of serving stale data."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "project"
            root.mkdir()
            sample = root / "sample.py"
            sample.write_text(
                '"""Documented module."""\n\n\ndef answer():\n'
                '    """Return the answer."""\n    return 42\n',
                encoding="utf-8",
            )
            cache = Path(tmp) / "cache" / "langfix.json"

            first = self.run_cli(root, cache)
            self.assertEqual(first["average_score"], 100)

            sample.write_text("def broken(\n", encoding="utf-8")
            updated = self.run_cli(root, cache)

            self.assertEqual(updated["average_score"], 0)
            self.assertEqual(updated["vibe"], "FAIL")
            self.assertFalse(updated["files"][0].get("cached", False))

    def test_empty_project_is_skipped_not_failed(self):
        """Report empty directories as SKIPPED instead of failing with score zero."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "empty"
            root.mkdir()
            result = self.run_cli(root, Path(tmp) / "cache.json")
            self.assertEqual(result["status"], "skipped")
            self.assertEqual(result["vibe"], "SKIPPED")
            self.assertIsNone(result["average_score"])
            self.assertEqual(result["files"], [])

    def test_sarif_report_after_cached_json_preserves_findings(self):
        """Generate valid SARIF 2.1.0 findings even when reusing a populated cache."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "project"
            root.mkdir()
            (root / "broken.py").write_text("def broken(\n", encoding="utf-8")
            cache = Path(tmp) / "cache.json"

            self.run_cli(root, cache)

            work_dir = Path(tmp) / "out"
            work_dir.mkdir()
            previous_cwd = Path.cwd()
            argv = ["langfix", str(root), "--sarif", "--cache-file", str(cache)]
            try:
                os.chdir(work_dir)
                with (
                    patch.object(sys, "argv", argv),
                    contextlib.redirect_stdout(io.StringIO()),
                ):
                    langfix.main()
            finally:
                os.chdir(previous_cwd)

            sarif_path = work_dir / "langfix.sarif"
            self.assertTrue(sarif_path.is_file())
            sarif = json.loads(sarif_path.read_text(encoding="utf-8"))
            self.assertEqual(sarif["version"], "2.1.0")
            results = sarif["runs"][0]["results"]
            self.assertEqual(len(results), 1)
            self.assertIn(
                "broken.py",
                results[0]["locations"][0]["physicalLocation"]["artifactLocation"][
                    "uri"
                ],
            )

    def test_missing_directory_exits_with_code_one(self):
        """Exit cleanly with status 1 when given a nonexistent target directory."""
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "does-not-exist"
            argv = ["langfix", str(missing)]
            with (
                patch.object(sys, "argv", argv),
                contextlib.redirect_stdout(io.StringIO()),
                self.assertRaises(SystemExit) as ctx,
            ):
                langfix.main()
            self.assertEqual(ctx.exception.code, 1)

    def test_repo_gitignore_is_utf8_and_ignores_generated_artifacts(self):
        """Ensure .gitignore is valid UTF-8 text without NUL bytes and tracks no stale cache."""
        gitignore_bytes = (REPO_ROOT / ".gitignore").read_bytes()
        self.assertNotIn(b"\x00", gitignore_bytes)
        lines = gitignore_bytes.decode("utf-8").splitlines()
        self.assertIn(".langfix_cache.json", lines)
        self.assertIn("langfix.sarif", lines)
        self.assertFalse((REPO_ROOT / ".langfix_cache.json").exists())

    def test_reusable_workflow_isolates_json_report_from_sarif_scan(self):
        """Keep langfix-report.json outside the workspace so --sarif never scans it."""
        workflow = (
            REPO_ROOT / ".github" / "workflows" / "langfix-reusable.yml"
        ).read_text(encoding="utf-8")
        self.assertNotIn("langfix . --json > langfix-report.json", workflow)
        self.assertIn("$RUNNER_TEMP/langfix-reports/langfix-report.json", workflow)


if __name__ == "__main__":
    unittest.main()
