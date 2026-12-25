import hashlib
import json
import unittest
from fc011_historical_perf import verify_perf_identity, manifest_digest, verify_publication_identity, acquire_publication_files, github_evidence_reader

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


    def publication(self):
        revision = "d"*40
        prefix = "verification/perf/" + self.req["sha"] + "/run-123/"
        return {"sha": revision,
                "url": "https://api.github.com/repos/" + self.repo + "/commits/" + revision,
                "files": [{"filename": prefix + name, "status": "added"}
                          for name in ("GATE.json", "CHANGED_FILES_SHA256.txt")]}

    def test_publication_identity_only(self):
        result = verify_publication_identity(self.publication(), self.repo, self.req["sha"], 123)
        self.assertEqual(result["publication_sha"], "d"*40)
        self.assertEqual(result["evidence_state"], "PUBLICATION_IDENTITY_ONLY")

    def test_publication_rejects_replacement(self):
        commit = self.publication()
        commit["files"][0]["status"] = "modified"
        with self.assertRaises(ValueError):
            verify_publication_identity(commit, self.repo, self.req["sha"], 123)

    def test_publication_rejects_missing_duplicate_wrong_run(self):
        for kind in ("missing", "duplicate", "wrong_run", "wrong_repo", "short_sha"):
            commit = self.publication()
            run = 123
            if kind == "missing": commit["files"].pop()
            if kind == "duplicate": commit["files"].append(commit["files"][0])
            if kind == "wrong_run": run = 124
            if kind == "wrong_repo": commit["url"] = commit["url"].replace(self.repo, self.repo + "-B")
            if kind == "short_sha": commit["sha"] = "dddddddd"
            with self.subTest(kind=kind):
                with self.assertRaises(ValueError):
                    verify_publication_identity(commit, self.repo, self.req["sha"], run)


    def test_acquire_pinned_files(self):
        import io
        import tempfile
        from pathlib import Path
        commit = self.publication()
        prefix = "verification/perf/" + self.req["sha"] + "/run-123/"
        names = ("GATE.json", "metadata.json", "parent.json", "candidate.json",
                 "aa.json", "perf-report.json", "perf-deltas.csv")
        blobs = {prefix + name: name.encode() for name in names}
        blobs[prefix + "CHANGED_FILES_SHA256.txt"] = "".join(
            hashlib.sha256(raw).hexdigest() + "  " + path + "\n"
            for path, raw in blobs.items()).encode()
        def api(method, url):
            path = url.split("/contents/")[1].split("?")[0]
            self.assertTrue(url.endswith("?ref=" + commit["sha"]))
            raw = blobs[path]
            return {"type":"file", "path":path, "size":len(raw),
                    "sha":hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\x00"+raw).hexdigest()}
        def open_raw(repo, revision, path):
            self.assertEqual(repo, self.repo)
            self.assertEqual(revision, commit["sha"])
            return io.BytesIO(blobs[path])
        reader = github_evidence_reader(api, open_raw)
        with tempfile.TemporaryDirectory() as root:
            target = Path(root)/"verified"
            identity, files = acquire_publication_files(commit, self.repo, self.req["sha"], 123, reader, target)
            self.assertEqual(set(files), set(names))
            self.assertEqual(files["aa.json"].read_bytes(), b"aa.json")
            blobs[prefix+"aa.json"] = b"tampered"
            bad = Path(root)/"bad"
            with self.assertRaises(ValueError):
                acquire_publication_files(commit, self.repo, self.req["sha"], 123, reader, bad)
            self.assertFalse(bad.exists())

    def test_large_blob_exact_identity(self):
        import io
        import tempfile
        raw = b"x" * (17*1024*1024)
        path = "verification/perf/" + self.req["sha"] + "/run-123/aa.json"
        blob = hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\x00"+raw).hexdigest()
        digest = hashlib.sha256(raw).hexdigest()
        metadata = {"type":"file", "path":path, "size":len(raw), "sha":blob}
        class Bounded(io.BytesIO):
            def read(self, size=-1):
                if not 0 < size <= 256*1024:
                    raise AssertionError("unbounded read")
                return super().read(size)
        reader = github_evidence_reader(lambda method,url:metadata.copy(),
                                        lambda repo,revision,path:Bounded(raw))
        with tempfile.TemporaryFile() as sink:
            self.assertEqual(reader(self.repo,"d"*40,path,digest,sink),len(raw))
            self.assertEqual(sink.read(1),b"x")
            with self.assertRaises(ValueError):
                reader(self.repo,"d"*40,path,"0"*64,sink)
            self.assertEqual(sink.read(),b"")
            metadata["size"] += 1
            with self.assertRaises(ValueError):
                reader(self.repo,"d"*40,path,digest,sink)
            self.assertEqual(sink.read(),b"")

if __name__ == "__main__":
    unittest.main()
