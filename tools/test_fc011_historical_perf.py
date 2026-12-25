import hashlib
import json
import unittest
from fc011_historical_perf import verify_perf_identity, manifest_digest

class HistoricalPerfTests(unittest.TestCase):
    def setUp(self):
        self.repo = "gattomarcomix/FloppyCert"
        self.req = {"sha": "a"*40, "parent_sha": "b"*40}
        self.run = {"id": 123, "status": "completed", "conclusion": "success",
                    "head_branch": "main", "path": ".github/workflows/floppyc-perf-gate-experimental.yml",
                    "display_title": "PERF SHA " + self.req["sha"], "repository": {"full_name": self.repo}}
        self.gate = {"schema": "paired-perf-gate/v1", "candidate_sha": self.req["sha"],
                     "parent_sha": self.req["parent_sha"], "workflow_run_id": "123",
                     "workflow_run_url": "https://github.com/" + self.repo + "/actions/runs/123",
                     "overall_status": "PASS", "unit_tests": {"rc": 0, "status": "PASS"},
                     "paired_perf": {"workloads": 9, "modes": 4, "cells": 36, "warmups": 1,
                         "measured_runs": 5, "threshold_pct": 5.0, "aa_control_required": True,
                         "minimum_batch_duration_s": 1.0, "status": "PASS", "rc": 0,
                         "parent_build_rc": 0, "parent_perf_rc": 0,
                         "candidate_build_rc": 0, "candidate_perf_rc": 0}}
    def verify(self, digest=None):
        raw = json.dumps(self.gate).encode()
        return verify_perf_identity(self.req, self.run, self.gate, self.repo, raw,
                                    digest or hashlib.sha256(raw).hexdigest())
    def test_valid_identity_not_certification(self):
        self.assertEqual(self.verify()["certification"], "NOT_ESTABLISHED")
    def test_parent_mismatch(self):
        self.gate["parent_sha"] = "c"*40
        with self.assertRaises(ValueError): self.verify()
    def test_digest_mismatch(self):
        with self.assertRaises(ValueError): self.verify("0"*64)
    def test_reduced_cells(self):
        self.gate["paired_perf"]["cells"] = 35
        with self.assertRaises(ValueError): self.verify()
    def test_weakened_threshold(self):
        self.gate["paired_perf"]["threshold_pct"] = 6
        with self.assertRaises(ValueError): self.verify()
    def test_failed_run(self):
        self.run["conclusion"] = "failure"
        with self.assertRaises(ValueError): self.verify()
    def test_missing_aa(self):
        self.gate["paired_perf"]["aa_control_required"] = False
        with self.assertRaises(ValueError): self.verify()


    def test_manifest_exact_path(self):
        path = "verification/perf/" + self.req["sha"] + "/run-123/GATE.json"
        raw = ("a"*64 + "  " + path + "\n").encode()
        self.assertEqual(manifest_digest(raw, self.req["sha"], 123), "a"*64)
        with self.assertRaises(ValueError):
            manifest_digest(raw, self.req["sha"], 124)
        with self.assertRaises(ValueError):
            manifest_digest(raw + raw, self.req["sha"], 123)

    def test_manifest_rejects_malformed_and_traversal(self):
        for raw in (b"bad", ("a"*64 + "  ../GATE.json\n").encode(),
                    ("a"*64 + "  /GATE.json\n").encode()):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    manifest_digest(raw, self.req["sha"], 123)

if __name__ == "__main__":
    unittest.main()
