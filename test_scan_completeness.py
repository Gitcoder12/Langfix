import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import langfix


class TestLangfixScanCompleteness(unittest.TestCase):
    def test_repeated_cached_scan_still_reports_every_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "sample.json").write_text('{"valid": true}', encoding="utf-8")
            cache_path = root / ".langfix_cache.json"
            outputs = []
            with patch.object(langfix, "CACHE_FILE", str(cache_path)), patch("sys.argv", ["langfix", tmp, "--json"]):
                for _ in range(2):
                    output = io.StringIO()
                    with contextlib.redirect_stdout(output):
                        langfix.main()
                    outputs.append(json.loads(output.getvalue()))
            self.assertEqual(len(outputs[0]["files"]), 1)
            self.assertEqual(len(outputs[1]["files"]), 1)
            self.assertEqual(outputs[0]["files"][0]["file"], outputs[1]["files"][0]["file"])
            self.assertEqual(outputs[0]["average_score"], outputs[1]["average_score"])

    def test_sha256_fingerprint_is_64_hex_characters(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.txt"
            path.write_text("hello", encoding="utf-8")
            digest = langfix.get_file_hash(str(path))
            self.assertEqual(len(digest), 64)
            self.assertTrue(all(char in "0123456789abcdef" for char in digest))


if __name__ == "__main__":
    unittest.main()
