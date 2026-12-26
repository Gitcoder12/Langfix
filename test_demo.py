"""Tests for the executable messy-code demo."""

import contextlib
import io
import unittest

from demo import build_cases, run_demo


class TestMessyCodeDemo(unittest.TestCase):
    """Regression suite for the deterministic messy-code demonstration."""

    def test_demo_contains_valid_and_invalid_inputs(self):
        """Include both repairable messy samples and deliberately invalid samples."""
        cases = build_cases()
        self.assertGreaterEqual(len(cases), 6)
        self.assertTrue(any(case.expect_repair for case in cases))
        self.assertTrue(any(not case.expect_repair for case in cases))

    def test_demo_is_deterministic(self):
        """Produce identical case ordering and content for a given seed."""
        first = [(case.name, case.source) for case in build_cases(42)]
        second = [(case.name, case.source) for case in build_cases(42)]
        self.assertEqual(first, second)

    def test_invalid_python_sample_is_multiline_and_missing_colon(self):
        """Ensure the invalid Python sample uses a real newline, not literal \\n."""
        cases_by_name = {case.name: case for case in build_cases()}
        broken = cases_by_name["python-invalid"].source
        self.assertNotIn("\\n", broken)
        self.assertEqual(len(broken.splitlines()), 2)
        self.assertTrue(broken.splitlines()[0].startswith("def broken("))

    def test_every_case_passes_and_invalid_code_is_preserved(self):
        """Verify all demo cases pass and invalid inputs are preserved unchanged."""
        results = run_demo(show=False)
        self.assertTrue(all(item["passed"] for item in results))
        invalid = [item for item in results if not item["expected_repair"]]
        self.assertTrue(invalid)
        self.assertTrue(all(not item["changed"] for item in invalid))
        self.assertTrue(all(item["valid_before"] is False for item in invalid))

    def test_show_output_separates_removed_and_added_diff_lines(self):
        """Render clean unified diff lines without jamming '-' and '+' onto one line."""
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            run_demo(show=True, seed=2026)
        text = output.getvalue()
        self.assertIn("RESULT: 7/7 cases passed", text)
        self.assertIn("\\ Added missing final newline", text)
        for line in text.splitlines():
            if line.startswith("-") and not line.startswith("---"):
                self.assertNotIn("+def ", line)
                self.assertNotIn('+"', line)
                self.assertNotIn("+{", line)


if __name__ == "__main__":
    unittest.main()
