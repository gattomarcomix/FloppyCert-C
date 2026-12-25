"""Synthetic evidence contract tests; never a product FULL certification."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from fc014_aggregate import main
from fc014_receipt import verify, persist, classify_terminal_run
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

    def test_terminal_classification(self):
        for conclusion, expected in (("success", "VERIFY_REQUIRED"), ("failure", "FAIL"),
                                     ("cancelled", "CERT_CANCELLED"), ("timed_out", "CERT_TIMEOUT"),
                                     ("unexpected", "CERT_UNKNOWN_FAIL"), (None, "CERT_UNKNOWN_FAIL")):
            with self.subTest(conclusion=conclusion):
                self.assertEqual(classify_terminal_run(dict(status="completed", conclusion=conclusion)), expected)
        self.assertEqual(classify_terminal_run(dict(status="in_progress")), "PENDING")

    def test_receipt_contract(self):
        main(self.root, self.out, SHA)
        run = dict(status="completed", conclusion="success", repository="owner/repo",
                   head_sha="b" * 40, id=123, run_attempt=1, event="issue_comment")
        receipt = dict(schema="fc014-run-evidence/v1", candidate_sha=SHA,
                       request_id="REQ-1", event="issue_comment",
                       repository=run["repository"], infrastructure_sha=run["head_sha"],
                       run_id="123", run_attempt="1",
                       report_sha256={s: hashlib.sha256(
                           (self.out / f"{s}-report.json").read_bytes()).hexdigest()
                           for s in ("functional", "san")})
        path = self.out / "run-evidence.json"
        path.write_text(json.dumps(receipt))
        self.assertEqual(verify(self.out, SHA, "REQ-1", run), receipt)
        for key, value in (("request_id", "OTHER"), ("run_attempt", "2"),
                           ("event", "push"), ("candidate_sha", "c" * 40)):
            with self.subTest(key=key):
                path.write_text(json.dumps(dict(receipt, **{key: value})))
                with self.assertRaisesRegex(ValueError, "identity mismatch"):
                    verify(self.out, SHA, "REQ-1", run)
        path.write_text(json.dumps(receipt))
        with self.assertRaisesRegex(ValueError, "Nonterminal"):
            verify(self.out, SHA, "REQ-1", dict(run, status="in_progress"))
        request = dict(sha=SHA, request_id="REQ-1", requester="LINE-0",
                       branch="line/0-ci001-fcpi-intake")
        registry = self.root.parent / "registry"
        target = persist(self.out, registry, request, run)
        original = target.read_bytes()
        self.assertEqual(persist(self.out, registry, request, run), target)
        self.assertEqual(json.loads(original)["state"], "PASS")
        with self.assertRaisesRegex(ValueError, "Conflicting immutable"):
            persist(self.out, registry, dict(request, requester="OTHER"), run)
        self.assertEqual(target.read_bytes(), original)
        report = self.out / "san-report.json"
        report.write_text("{}")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            verify(self.out, SHA, "REQ-1", run)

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

    def test_nonpass_zero_summary(self):
        path = self.root / "fc014-san-linear-off" / "cell.json"
        original = json.loads(path.read_text())
        for index, status in enumerate(("SKIP", "ERROR", "UNKNOWN", "", "CANCELLED")):
            with self.subTest(status=status):
                cell = json.loads(json.dumps(original))
                cell["results"][0]["status"] = status
                cell["summary"].update({"pass": 1, "fail": 0, "timeout": 0})
                path.write_text(json.dumps(cell))
                with self.assertRaisesRegex(ValueError, "FC013 failed"):
                    main(self.root, self.out.with_name(f"reports-{index}"), SHA)

    def test_failed_case(self):
        path = self.root / "fc014-san-linear-off" / "cell.json"
        cell = json.loads(path.read_text())
        cell["results"][0]["status"] = "FAIL"
        cell["summary"].update({"pass": 1, "fail": 1})
        path.write_text(json.dumps(cell))
        with self.assertRaisesRegex(ValueError, "FC013 failed"):
            main(self.root, self.out, SHA)
        report = json.loads((self.out / "san-report.json").read_text())
        self.assertEqual(report["overall_status"], "FAIL")
        self.assertTrue(any("INVALIDATING" in e for e in report["errors"]))


if __name__ == "__main__":
    unittest.main()
