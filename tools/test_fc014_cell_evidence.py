#!/usr/bin/env python3
"""Contract tests for FC014 cell evidence, including complete failing cells."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).with_name("fc014_cell_evidence.py")


class CellEvidenceTests(unittest.TestCase):
    def test_complete_failed_cell_is_preserved(self):
        with tempfile.TemporaryDirectory(prefix="fc014-cell-evidence-") as tmp:
            root = Path(tmp)
            source = root / "source"
            tests = source / "tests"
            tests.mkdir(parents=True)
            src = tests / "one.c"
            exp = tests / "one.expect"
            src.write_text("int main(void) { return 0; }\\n")
            exp.write_text("ok\\n")
            subprocess.run(["git", "init", "-q", str(source)], check=True)
            env = dict(os.environ, GIT_AUTHOR_NAME="FC014 test", GIT_AUTHOR_EMAIL="fc014-test@example.invalid",
                       GIT_COMMITTER_NAME="FC014 test", GIT_COMMITTER_EMAIL="fc014-test@example.invalid")
            subprocess.run(["git", "-C", str(source), "add", "tests"], check=True, env=env)
            subprocess.run(["git", "-C", str(source), "commit", "-qm", "fixture"], check=True, env=env)
            sha = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
            source_hash = hashlib.sha256(src.read_bytes()).hexdigest()
            expect_hash = hashlib.sha256(exp.read_bytes()).hexdigest()
            cell = root / "raw"
            cell.mkdir()
            manifest = {
                "sha": sha, "san": False, "mode": "LINEAR", "accel": "0",
                "tests": [{"test": "one", "source_sha256": source_hash, "expect_sha256": expect_hash}],
            }
            (cell / "manifest.json").write_text(json.dumps(manifest))
            result = {
                "sha": sha, "mode": "LINEAR", "accel": "0", "san": False,
                "pass": False, "complete": True, "runner_rc": 1, "expected": 1, "observed": 1,
            }
            (cell / "result.json").write_text(json.dumps(result))
            row = {
                "test": "one", "mode": "LINEAR", "accel": "0", "stderr": "",
                "returncode": 1, "matched": False, "timed_out": False,
            }
            (cell / "cases.jsonl").write_text(json.dumps(row) + "\\n")
            output = root / "evidence"
            subprocess.run(
                [sys.executable, str(SCRIPT), str(source), str(cell), str(output), sha, "linear-off"],
                check=True,
            )
            evidence = json.loads((output / "cell.json").read_text())
            self.assertEqual(evidence["results"][0]["status"], "FAIL")
            self.assertEqual(evidence["summary"], {"pass": 0, "fail": 1, "timeout": 0})
            self.assertEqual(evidence["expected"], 1)
            self.assertEqual(evidence["observed"], 1)


if __name__ == "__main__":
    unittest.main()
