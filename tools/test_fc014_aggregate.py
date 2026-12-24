"""Synthetic evidence contract tests; never a product FULL certification."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from fc014_aggregate import main
from fc013_coverage_validator import CONFIGS

SHA = "a" * 40


class AggregateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "artifacts"
        self.root.mkdir()
        self.out = self.root.parent / "reports"
        manifest = b'{"tests":["one","two"]}'
        for suite in ("functional", "san"):
            for config in CONFIGS:
                folder = self.root / f"fc014-{suite}-{config}"
                folder.mkdir()
                (folder / "manifest.json").write_bytes(manifest)
                cell = dict(candidate_sha=SHA, configuration=config,
                            san=suite == "san",
                            manifest_sha256=hashlib.sha256(manifest).hexdigest(),
                            results=[dict(id=i, status="PASS") for i in ("one", "two")],
                            summary=dict(pass_=2, fail=0, timeout=0))
                cell["summary"]["pass"] = cell["summary"].pop("pass_")
                (folder / "cell.json").write_text(json.dumps(cell))

    def test_complete(self):
        main(self.root, self.out, SHA)
        for suite in ("functional", "san"):
            report = json.loads((self.out / f"{suite}-report.json").read_text())
            self.assertEqual(report["overall_status"], "PASS")

    def test_missing_cell(self):
        (self.root / "fc014-san-linear-on").rename(self.root.parent / "missing")
        with self.assertRaisesRegex(ValueError, "artifact matrix mismatch"):
            main(self.root, self.out, SHA)

    def test_extra_cell(self):
        (self.root / "fc014-extra").mkdir()
        with self.assertRaisesRegex(ValueError, "artifact matrix mismatch"):
            main(self.root, self.out, SHA)

    def test_wrong_sha(self):
        path = self.root / "fc014-functional-linear-off" / "cell.json"
        cell = json.loads(path.read_text())
        cell["candidate_sha"] = "b" * 40
        path.write_text(json.dumps(cell))
        with self.assertRaisesRegex(ValueError, "Invalid evidence"):
            main(self.root, self.out, SHA)

    def test_failed_case(self):
        path = self.root / "fc014-san-linear-off" / "cell.json"
        cell = json.loads(path.read_text())
        cell["results"][0]["status"] = "FAIL"
        cell["summary"].update({"pass": 1, "fail": 1})
        path.write_text(json.dumps(cell))
        with self.assertRaisesRegex(ValueError, "FC013 failed"):
            main(self.root, self.out, SHA)


if __name__ == "__main__":
    unittest.main()
