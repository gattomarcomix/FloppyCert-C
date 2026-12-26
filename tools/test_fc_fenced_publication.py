import json
import unittest
from fc_blob_identity import git_blob_sha
from fc_fenced_publication import fenced_publish


class FakeRepository:
    def __init__(self):
        self.head = "1"*40
        self.fence = dict(object_id="test.object", epoch=41, writer="node-A")
        self.raw = b"old"
        self.fence_raw = json.dumps(self.fence).encode()
        self.calls = 0
        self.race = None

    def transfer(self):
        self.head = "2"*40
        self.fence_raw = json.dumps(dict(self.fence, epoch=42, writer="node-B")).encode()

    def read(self, repo, suffix):
        if suffix == "/git/ref/heads/main":
            return dict(ref="refs/heads/main", object=dict(type="commit", sha=self.head))
        if suffix.startswith("/git/commits/"):
            return dict(sha=self.head, tree=dict(sha="3"*40))
        if suffix == "/git/trees/"+"3"*40:
            return dict(sha="3"*40, truncated=False, tree=[
                dict(path="fence.json", type="blob", mode="100644", sha=git_blob_sha(self.fence_raw)),
                dict(path="object.bin", type="blob", mode="100644", sha=git_blob_sha(self.raw))])
        raise AssertionError(suffix)

    def read_blob(self, repo, oid):
        raw = self.fence_raw
        if self.race == "after_fence":
            self.transfer()
        return raw

    def execute(self, query, variables):
        import base64
        self.calls += 1
        if self.race == "at_commit":
            self.transfer()
        request = variables["input"]
        if request["expectedHeadOid"] != self.head:
            return dict(errors=[dict(type="STALE_DATA", path=["createCommitOnBranch"])])
        self.raw = base64.b64decode(request["fileChanges"]["additions"][0]["contents"])
        self.head = "4"*40
        return dict(data=dict(createCommitOnBranch=dict(commit=dict(oid=self.head))))


class PublicationTests(unittest.TestCase):
    def publish(self, repo, **overrides):
        args = dict(repository="owner/repo", branch="main", fence_path="fence.json",
                    object_path="object.bin", object_id="test.object",
                    authenticated_writer="node-A", presented=repo.fence,
                    expected_head="1"*40, previous_blob=git_blob_sha(b"old"),
                    raw=b"new", message="publish", read=repo.read,
                    read_blob=repo.read_blob, execute=repo.execute)
        args.update(overrides)
        return fenced_publish(**args)

    def test_success(self):
        repo = FakeRepository()
        self.assertEqual(self.publish(repo), ("COMMITTED", "4"*40))
        self.assertEqual(repo.raw, b"new")
        self.assertEqual(repo.calls, 1)

    def test_transfer_after_fence_read(self):
        repo = FakeRepository()
        repo.race = "after_fence"
        self.assertEqual(self.publish(repo), ("HOLD_PRECONDITION", None))
        self.assertEqual(repo.calls, 0)
        self.assertEqual(repo.raw, b"old")

    def test_transfer_at_commit(self):
        repo = FakeRepository()
        repo.race = "at_commit"
        self.assertEqual(self.publish(repo), ("CONFLICT", None))
        self.assertEqual(repo.calls, 1)
        self.assertEqual(repo.raw, b"old")

    def test_stale_and_wrong_identity(self):
        for overrides in (dict(authenticated_writer="node-B"), dict(object_id="other"),
                          dict(presented=dict(object_id="test.object", epoch=40, writer="node-A"))):
            repo = FakeRepository()
            self.assertEqual(self.publish(repo, **overrides), ("HOLD_STALE_FENCE", None))
            self.assertEqual(repo.calls, 0)

    def test_invalid_fence(self):
        for raw in (b"not json", b'{"epoch":41,"epoch":42}'):
            repo = FakeRepository()
            repo.fence_raw = raw
            self.assertEqual(self.publish(repo), ("HOLD_FENCE_UNVERIFIED", None))
            self.assertEqual(repo.calls, 0)
        repo = FakeRepository()
        self.assertEqual(self.publish(repo, read_blob=lambda *args: b"tampered"),
                         ("HOLD_FENCE_IDENTITY", None))
        self.assertEqual(repo.calls, 0)

    def test_path_and_head(self):
        repo = FakeRepository()
        self.assertEqual(self.publish(repo, object_path="fence.json"), ("HOLD_FENCE_PATH", None))
        self.assertEqual(self.publish(repo, expected_head="9"*40), ("HOLD_FENCE_PRECONDITION", None))
        self.assertEqual(repo.calls, 0)


class TransferRepository(FakeRepository):
    def execute(self, query, variables):
        import base64
        self.calls += 1
        request = variables["input"]
        if self.race == "at_commit":
            self.transfer()
        if request["expectedHeadOid"] != self.head:
            return dict(errors=[dict(type="STALE_DATA", path=["createCommitOnBranch"])])
        entry = request["fileChanges"]["additions"][0]
        if entry["path"] != "fence.json":
            raise AssertionError("unexpected path")
        self.fence_raw = base64.b64decode(entry["contents"])
        self.head = "4"*40
        if self.race == "lost_response":
            raise OSError("response lost")
        return dict(data=dict(createCommitOnBranch=dict(commit=dict(oid=self.head))))


class TransferTests(unittest.TestCase):
    def transfer(self, repo, **overrides):
        from fc_fenced_publication import transfer_fence
        args = dict(repository="owner/repo", branch="main", fence_path="fence.json",
                    object_id="test.object", expected_head="1"*40,
                    expected_fence=repo.fence, new_writer="node-B",
                    message="transfer", read=repo.read, read_blob=repo.read_blob,
                    execute=repo.execute, transfer_authorized=True)
        args.update(overrides)
        return transfer_fence(**args)

    def test_transfer_and_stale_second_request(self):
        repo = TransferRepository()
        self.assertEqual(self.transfer(repo), ("COMMITTED", "4"*40))
        self.assertEqual(json.loads(repo.fence_raw), dict(repo.fence, epoch=42, writer="node-B"))
        self.assertEqual(self.transfer(repo, new_writer="node-C"), ("HOLD_FENCE_PRECONDITION", None))
        self.assertEqual(repo.calls, 1)
        self.assertEqual(repo.raw, b"old")

    def test_reacquisition(self):
        repo = TransferRepository()
        self.assertEqual(self.transfer(repo, new_writer="node-A"), ("COMMITTED", "4"*40))
        self.assertEqual(json.loads(repo.fence_raw), dict(repo.fence, epoch=42))

    def test_unauthorized(self):
        for value in (False, None, 1, "true"):
            repo = TransferRepository()
            self.assertEqual(self.transfer(repo, transfer_authorized=value), ("HOLD_TRANSFER_AUTHORITY", None))
            self.assertEqual(repo.calls, 0)

    def test_concurrent_transfer(self):
        for race, expected, calls in (("after_fence", "HOLD_PRECONDITION", 0),
                                      ("at_commit", "CONFLICT", 1)):
            repo = TransferRepository()
            repo.race = race
            self.assertEqual(self.transfer(repo, new_writer="node-C"), (expected, None))
            self.assertEqual(repo.calls, calls)
            self.assertEqual(json.loads(repo.fence_raw)["writer"], "node-B")

    def test_lost_response(self):
        repo = TransferRepository()
        repo.race = "lost_response"
        self.assertEqual(self.transfer(repo), ("CONTENT_CONVERGED", None))
        self.assertEqual(repo.calls, 1)
        self.assertEqual(json.loads(repo.fence_raw)["epoch"], 42)

    def test_invalid_evidence(self):
        for overrides, expected in (
                (dict(object_id="other"), "HOLD_FENCE_IDENTITY"),
                (dict(expected_fence=dict(object_id="test.object", epoch=40, writer="node-A")), "HOLD_STALE_FENCE"),
                (dict(new_writer=""), "HOLD_FENCE_UNVERIFIED"),
                (dict(read_blob=lambda *args: b"tampered"), "HOLD_FENCE_IDENTITY")):
            repo = TransferRepository()
            self.assertEqual(self.transfer(repo, **overrides), (expected, None))
            self.assertEqual(repo.calls, 0)
        for raw in (b"not json", b'{"epoch":41,"epoch":42}'):
            repo = TransferRepository()
            repo.fence_raw = raw
            self.assertEqual(self.transfer(repo), ("HOLD_FENCE_UNVERIFIED", None))
            self.assertEqual(repo.calls, 0)


class ReconcileTests(unittest.TestCase):
    def reconcile(self, repo, **overrides):
        from fc_fenced_publication import reconcile_exclusive
        args = dict(contract=dict(schema_version=1, object_id="test.object",
                    strategy="EXCLUSIVE", authority="node-A",
                    visibility="PRIVATE", freshness_seconds=60),
                    previous=41, candidate=42, previous_raw=b"old",
                    candidate_raw=b"new", previous_blob=git_blob_sha(b"old"),
                    candidate_blob=git_blob_sha(b"new"), repository="owner/repo",
                    branch="main", fence_path="fence.json", object_path="object.bin",
                    authenticated_writer="node-A", presented=repo.fence,
                    expected_head="1"*40, message="reconcile", read=repo.read,
                    read_blob=repo.read_blob, execute=repo.execute,
                    authority_verified=True, freshness_verified=True)
        args.update(overrides)
        return reconcile_exclusive(**args)

    def test_advance(self):
        repo = FakeRepository()
        self.assertEqual(self.reconcile(repo), ("COMMITTED", "4"*40))
        self.assertEqual(repo.raw, b"new")
        self.assertEqual(repo.calls, 1)

    def test_nonadvance(self):
        for overrides, expected in (
                (dict(candidate=40), "ROLLBACK"),
                (dict(candidate=41), "CONFLICT"),
                (dict(candidate=41, candidate_raw=b"old", candidate_blob=git_blob_sha(b"old")), "UNCHANGED"),
                (dict(authority_verified=False), "HOLD"),
                (dict(freshness_verified=1), "HOLD"),
                (dict(candidate_raw=b"tampered"), "HOLD"),
                (dict(previous_raw=b"tampered"), "HOLD")):
            repo = FakeRepository()
            self.assertEqual(self.reconcile(repo, **overrides), (expected, None))
            self.assertEqual(repo.calls, 0)
            self.assertEqual(repo.raw, b"old")

    def test_other_strategies(self):
        for strategy in ("AUTHORITATIVE", "MERGEABLE", "APPEND_ONLY"):
            repo = FakeRepository()
            contract = dict(schema_version=1, object_id="test.object",
                            strategy=strategy, authority="node-A",
                            visibility="PRIVATE", freshness_seconds=60)
            self.assertEqual(self.reconcile(repo, contract=contract), ("HOLD", None))
            self.assertEqual(repo.calls, 0)

    def test_stale_writer(self):
        repo = FakeRepository()
        self.assertEqual(self.reconcile(repo, authenticated_writer="node-B"),
                         ("HOLD_STALE_FENCE", None))
        self.assertEqual(repo.calls, 0)

    def test_concurrent_transfer(self):
        for race, expected, calls in (("after_fence", "HOLD_PRECONDITION", 0),
                                      ("at_commit", "CONFLICT", 1)):
            repo = FakeRepository()
            repo.race = race
            self.assertEqual(self.reconcile(repo), (expected, None))
            self.assertEqual(repo.calls, calls)
            self.assertEqual(repo.raw, b"old")


if __name__ == "__main__":
    unittest.main()
