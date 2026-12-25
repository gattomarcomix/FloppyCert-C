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
            src.write_text("int main(void) { return 1; }\n")
            exp.write_text("ok\n")
            src2 = tests / "two.c"
            exp2 = tests / "two.expect"
            src2.write_text("int main(void) { return 0; }\n")
            exp2.write_text("ok\n")
            src3 = tests / "three.c"
            exp3 = tests / "three.expect"
            src3.write_text("int main(void) { return 2; }\n")
            exp3.write_text("ok\n")
            subprocess.run(["git", "init", "-q", str(source)], check=True)
            env = dict(os.environ, GIT_AUTHOR_NAME="FC014 test", GIT_AUTHOR_EMAIL="fc014-test@example.invalid",
                       GIT_COMMITTER_NAME="FC014 test", GIT_COMMITTER_EMAIL="fc014-test@example.invalid")
            subprocess.run(["git", "-C", str(source), "add", "tests"], check=True, env=env)
            subprocess.run(["git", "-C", str(source), "commit", "-qm", "fixture"], check=True, env=env)
            sha = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
            cell = root / "raw"
            cell.mkdir()
            manifest_tests = []
            for name, source_file, expect_file in (("one", src, exp), ("two", src2, exp2), ("three", src3, exp3)):
                manifest_tests.append({
                    "test": name,
                    "source_sha256": hashlib.sha256(source_file.read_bytes()).hexdigest(),
                    "expect_sha256": hashlib.sha256(expect_file.read_bytes()).hexdigest(),
                })
            manifest_tests.sort(key=lambda item: item["test"])
            manifest = {
                "sha": sha, "san": False, "mode": "LINEAR", "accel": "0",
                "tests": manifest_tests,
            }
            (cell / "manifest.json").write_text(json.dumps(manifest))
            result = {
                "sha": sha, "mode": "LINEAR", "accel": "0", "san": False,
                "pass": False, "complete": True, "runner_rc": 1, "expected": 3, "observed": 3,
            }
            (cell / "result.json").write_text(json.dumps(result))
            rows = [
                {"test": "one", "mode": "LINEAR", "accel": "0", "stderr": "signal 11",
                 "returncode": -11, "matched": False, "timed_out": False},
                {"test": "two", "mode": "LINEAR", "accel": "0", "stderr": "",
                 "returncode": 0, "matched": True, "timed_out": False},
                {"test": "three", "mode": "LINEAR", "accel": "0", "stderr": None,
                 "returncode": -1, "matched": False, "timed_out": True},
            ]
            (cell / "cases.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
            output = root / "evidence"
            subprocess.run(
                [sys.executable, str(SCRIPT), str(source), str(cell), str(output), sha, "linear-off"],
                check=True,
            )
            evidence = json.loads((output / "cell.json").read_text())
            self.assertEqual([x["status"] for x in evidence["results"]], ["FAIL", "PASS", "TIMEOUT"])
            self.assertEqual(evidence["summary"], {"pass": 1, "fail": 1, "timeout": 1})
            self.assertEqual(evidence["expected"], 3)
            self.assertEqual(evidence["observed"], 3)


if __name__ == "__main__":
    unittest.main()
