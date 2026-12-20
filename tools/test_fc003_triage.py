"""FC003 offline tests: no network or private evidence."""
import unittest
from fc003_triage import ledger, render

A = "a" * 40


def branch():
    return [{"name": "line/2-bytecode", "commit": {"sha": A}}]


def run(status="completed", conclusion="failure"):
    return [{"id": 123, "display_title": "R3 SHA " + A,
             "status": status, "conclusion": conclusion}]


class TriageTests(unittest.TestCase):
    def test_not_run(self):
        item = ledger(branch(), [])["entries"][0]
        self.assertEqual(item["next_step"], "REQUEST_SHA_PINNED_R3")
        self.assertIsNone(item["owner"])

    def test_failure_does_not_invent_cause(self):
        item = ledger(branch(), run())["entries"][0]
        self.assertEqual(item["next_step"], "INSPECT_FIRST_BLOCKING_ERROR")
        self.assertIsNone(item["first_verified_error"])
        self.assertIsNone(item["fix_sha"])
        self.assertEqual(item["run_ids"], [123])

    def test_success_is_not_functional_certification(self):
        item = ledger(branch(), run(conclusion="success"))["entries"][0]
        self.assertEqual(item["next_step"], "FUNCTIONAL_GATES_PENDING")
        self.assertEqual(item["functional_certification"], "NOT_ESTABLISHED")

    def test_incomplete_and_ambiguous_are_held(self):
        self.assertEqual(ledger(branch(), run(status="queued"))["entries"][0]["next_step"], "WAIT_FOR_RUN")
        self.assertEqual(ledger(branch(), run() * 2)["entries"][0]["next_step"], "MANUAL_HISTORY_RECONCILIATION")

    def test_deterministic(self):
        self.assertEqual(render(branch(), run()), render(branch(), run()))


if __name__ == "__main__":
    unittest.main()
