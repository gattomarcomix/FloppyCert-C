import unittest
from unittest.mock import Mock
from fc_federated_identity import FLEET, HUB
from fc_federated_publication import reconcile_federated
from fc_blob_identity import git_blob_sha
from test_fc_fenced_publication import FakeRepository


class FederatedPublicationTests(unittest.TestCase):
    def invoke(self, repo, **overrides):
        worker = FLEET[1]
        repo.fence["writer"] = worker
        import json
        repo.fence_raw = json.dumps(repo.fence).encode()
        args = dict(contract=dict(schema_version=1, object_id="test.object",
                    authority="logical.owner", strategy="EXCLUSIVE",
                    visibility="PRIVATE", freshness_seconds=60),
                    binding=dict(object_id="test.object", authority="logical.owner",
                                 publish=[worker], transfer=[HUB]),
                    previous=41, candidate=42, previous_raw=b"old",
                    candidate_raw=b"new", previous_blob=git_blob_sha(b"old"),
                    candidate_blob=git_blob_sha(b"new"), repository=HUB,
                    branch="main", fence_path="fence.json", object_path="object.bin",
                    authenticated_writer=worker, presented=repo.fence,
                    expected_head="1"*40, message="federated publication",
                    read=Mock(wraps=repo.read), read_blob=Mock(wraps=repo.read_blob),
                    execute=Mock(wraps=repo.execute), policy_verified=True,
                    freshness_verified=True)
        args.update(overrides)
        return reconcile_federated(**args), args

    def test_denied_no_io(self):
        for overrides, expected in (
                (dict(repository=FLEET[1]), "HOLD_AUTHORITY_LOCATION"),
                (dict(branch="dev"), "HOLD_AUTHORITY_LOCATION"),
                (dict(authenticated_writer=HUB), "HOLD_PUBLICATION_AUTHORITY"),
                (dict(authenticated_writer=FLEET[2]), "HOLD_PUBLICATION_AUTHORITY"),
                (dict(policy_verified=False), "HOLD_PUBLICATION_AUTHORITY"),
                (dict(policy_verified=1), "HOLD_PUBLICATION_AUTHORITY"),
                (dict(binding=None), "HOLD_PUBLICATION_AUTHORITY")):
            repo = FakeRepository()
            result, args = self.invoke(repo, **overrides)
            self.assertEqual(result, (expected, None))
            for key in ("read", "read_blob", "execute"):
                args[key].assert_not_called()
            self.assertEqual(repo.raw, b"old")

    def test_authorized_commit(self):
        repo = FakeRepository()
        result, args = self.invoke(repo)
        self.assertEqual(result, ("COMMITTED", "4"*40))
        self.assertEqual(repo.raw, b"new")
        args["execute"].assert_called_once()

    def test_authorized_but_stale(self):
        repo = FakeRepository()
        result, args = self.invoke(repo, presented=dict(
            object_id="test.object", epoch=40, writer=FLEET[1]))
        self.assertEqual(result, ("HOLD_STALE_FENCE", None))
        args["execute"].assert_not_called()

    def test_concurrent_transfer(self):
        for race, expected, calls in (("after_fence", "HOLD_PRECONDITION", 0),
                                      ("at_commit", "CONFLICT", 1)):
            repo = FakeRepository()
            repo.race = race
            result, args = self.invoke(repo)
            self.assertEqual(result, (expected, None))
            self.assertEqual(args["execute"].call_count, calls)
            self.assertEqual(repo.raw, b"old")


class FederatedTransferTests(unittest.TestCase):
    def invoke(self, repo, **overrides):
        import json
        from fc_federated_publication import transfer_federated
        repo.fence["writer"] = FLEET[1]
        repo.fence_raw = json.dumps(repo.fence).encode()
        args = dict(contract=dict(schema_version=1, object_id="test.object",
                    authority="logical.owner", strategy="EXCLUSIVE",
                    visibility="PRIVATE", freshness_seconds=60),
                    binding=dict(object_id="test.object", authority="logical.owner",
                                 publish=[FLEET[1], FLEET[2]], transfer=[HUB]),
                    repository=HUB, branch="main", fence_path="fence.json",
                    authenticated_worker=HUB, expected_head="1"*40,
                    expected_fence=repo.fence, new_writer=FLEET[2],
                    message="transfer", read=Mock(wraps=repo.read),
                    read_blob=Mock(wraps=repo.read_blob),
                    execute=Mock(wraps=repo.execute), policy_verified=True)
        args.update(overrides)
        return transfer_federated(**args), args

    def test_denial_no_io(self):
        from test_fc_fenced_publication import TransferRepository
        for overrides, expected in (
                (dict(repository=FLEET[1]), "HOLD_AUTHORITY_LOCATION"),
                (dict(branch="dev"), "HOLD_AUTHORITY_LOCATION"),
                (dict(authenticated_worker=FLEET[1]), "HOLD_TRANSFER_AUTHORITY"),
                (dict(policy_verified=False), "HOLD_TRANSFER_AUTHORITY"),
                (dict(policy_verified=1), "HOLD_TRANSFER_AUTHORITY"),
                (dict(new_writer=FLEET[3]), "HOLD_RECIPIENT_AUTHORITY"),
                (dict(new_writer=HUB), "HOLD_RECIPIENT_AUTHORITY"),
                (dict(new_writer="foreign"), "HOLD_RECIPIENT_AUTHORITY")):
            repo = TransferRepository()
            result, args = self.invoke(repo, **overrides)
            self.assertEqual(result, (expected, None))
            for key in ("read", "read_blob", "execute"):
                args[key].assert_not_called()
            self.assertEqual(repo.head, "1"*40)

    def test_transfer_and_reacquire(self):
        import json
        from fc_writer_fence import fence_matches
        from test_fc_fenced_publication import TransferRepository
        for recipient in (FLEET[1], FLEET[2]):
            repo = TransferRepository()
            result, args = self.invoke(repo, new_writer=recipient)
            self.assertEqual(result, ("COMMITTED", "4"*40))
            current = json.loads(repo.fence_raw)
            self.assertEqual(current, dict(repo.fence, epoch=42, writer=recipient))
            self.assertFalse(fence_matches(current, repo.fence, "test.object", FLEET[1]))
            self.assertTrue(fence_matches(current, current, "test.object", recipient))
            self.assertEqual(repo.raw, b"old")
            args["execute"].assert_called_once()

    def test_races_and_lost_response(self):
        import json
        from test_fc_fenced_publication import TransferRepository
        for race, expected, calls in (("after_fence", "HOLD_PRECONDITION", 0),
                                      ("at_commit", "CONFLICT", 1),
                                      ("lost_response", "CONTENT_CONVERGED", 1)):
            repo = TransferRepository()
            repo.race = race
            result, args = self.invoke(repo)
            self.assertEqual(result, (expected, None))
            self.assertEqual(args["execute"].call_count, calls)
            self.assertEqual(repo.raw, b"old")
            self.assertEqual(json.loads(repo.fence_raw)["writer"],
                             FLEET[2] if race == "lost_response" else "node-B")


class PinnedRepository(FakeRepository):
    def __init__(self):
        import json
        super().__init__()
        self.fence["writer"] = FLEET[1]
        self.fence_raw = json.dumps(self.fence).encode()
        self.policy = dict(contract=dict(schema_version=1, object_id="test.object",
                           authority="logical.owner", strategy="EXCLUSIVE",
                           visibility="PRIVATE", freshness_seconds=60),
                           binding=dict(object_id="test.object", authority="logical.owner",
                           publish=[FLEET[1]], transfer=[HUB]),
                           fence_path="fence.json", object_path="object.bin")
        self.policy_race = None

    def policy_bytes(self):
        import json
        return json.dumps(self.policy).encode()

    def revoke(self):
        self.policy["binding"]["publish"] = []
        self.head = "2"*40

    def read(self, repo, suffix):
        result = super().read(repo, suffix)
        if suffix == "/git/trees/"+"3"*40:
            result["tree"].append(dict(path="policy.json", type="blob",
                mode="100644", sha=git_blob_sha(self.policy_bytes())))
        return result

    def read_blob(self, repo, oid):
        raw = self.policy_bytes()
        if oid == git_blob_sha(raw):
            if self.policy_race == "after_policy":
                self.revoke()
            return raw
        return super().read_blob(repo, oid)

    def execute(self, query, variables):
        if self.policy_race == "at_commit":
            self.revoke()
        return super().execute(query, variables)


class PinnedPublicationTests(unittest.TestCase):
    def invoke(self, repo, **overrides):
        from fc_federated_publication import reconcile_pinned
        args = dict(previous=41, candidate=42, previous_raw=b"old",
                    candidate_raw=b"new", previous_blob=git_blob_sha(b"old"),
                    candidate_blob=git_blob_sha(b"new"), policy_path="policy.json",
                    authenticated_writer=FLEET[1], presented=repo.fence,
                    expected_head="1"*40, message="pinned publish",
                    read=Mock(wraps=repo.read), read_blob=Mock(wraps=repo.read_blob),
                    execute=Mock(wraps=repo.execute), freshness_verified=True)
        args.update(overrides)
        return reconcile_pinned(**args), args

    def test_pinned_success(self):
        repo = PinnedRepository()
        result, args = self.invoke(repo)
        self.assertEqual(result, ("COMMITTED", "4"*40))
        self.assertEqual(repo.raw, b"new")
        args["execute"].assert_called_once()
        request = args["execute"].call_args.args[1]["input"]
        self.assertEqual(request["expectedHeadOid"], "1"*40)
        self.assertEqual(request["fileChanges"]["additions"][0]["path"], "object.bin")

    def test_revocation_races(self):
        for race, expected, calls in (
                ("after_policy", "HOLD_FENCE_PRECONDITION", 0),
                ("at_commit", "CONFLICT", 1)):
            repo = PinnedRepository()
            repo.policy_race = race
            result, args = self.invoke(repo)
            self.assertEqual(result, (expected, None))
            self.assertEqual(args["execute"].call_count, calls)
            self.assertEqual(repo.raw, b"old")
            self.assertEqual(repo.policy["binding"]["publish"], [])

    def test_revoked_or_invalid_policy(self):
        for kind, expected in (("revoked", "HOLD_PUBLICATION_AUTHORITY"),
                               ("overlap", "HOLD_POLICY_UNVERIFIED"),
                               ("missing", "HOLD_POLICY_UNVERIFIED"),
                               ("stale", "HOLD_POLICY_UNVERIFIED")):
            repo = PinnedRepository()
            overrides = {}
            if kind == "revoked":
                repo.policy["binding"]["publish"] = []
            elif kind == "overlap":
                repo.policy["object_path"] = "policy.json"
            elif kind == "missing":
                overrides["policy_path"] = "missing.json"
            else:
                overrides["expected_head"] = "9"*40
            result, args = self.invoke(repo, **overrides)
            self.assertEqual(result, (expected, None))
            args["execute"].assert_not_called()
            self.assertEqual(repo.raw, b"old")


class PinnedTransferRepository(PinnedRepository):
    def __init__(self):
        super().__init__()
        self.policy["binding"]["publish"].append(FLEET[2])
        self.revoked_grant = "transfer"

    def revoke(self):
        self.policy["binding"][self.revoked_grant] = []
        self.head = "2"*40

    def execute(self, query, variables):
        from test_fc_fenced_publication import TransferRepository
        if self.policy_race == "at_commit":
            self.revoke()
        return TransferRepository.execute(self, query, variables)


class PinnedTransferTests(unittest.TestCase):
    def invoke(self, repo, **overrides):
        from fc_federated_publication import transfer_pinned
        args = dict(policy_path="policy.json", authenticated_worker=HUB,
                    expected_head="1"*40, expected_fence=repo.fence,
                    new_writer=FLEET[2], message="pinned transfer",
                    read=Mock(wraps=repo.read), read_blob=Mock(wraps=repo.read_blob),
                    execute=Mock(wraps=repo.execute))
        args.update(overrides)
        return transfer_pinned(**args), args

    def test_success(self):
        import json
        repo = PinnedTransferRepository()
        result, args = self.invoke(repo)
        self.assertEqual(result, ("COMMITTED", "4"*40))
        self.assertEqual(json.loads(repo.fence_raw),
                         dict(repo.fence, epoch=42, writer=FLEET[2]))
        self.assertEqual(repo.raw, b"old")
        args["execute"].assert_called_once()
        request = args["execute"].call_args.args[1]["input"]
        self.assertEqual(request["expectedHeadOid"], "1"*40)
        self.assertEqual(request["fileChanges"]["additions"][0]["path"], "fence.json")

    def test_revocation_races(self):
        for grant in ("transfer", "publish"):
            for race, expected, calls in (
                    ("after_policy", "HOLD_FENCE_PRECONDITION", 0),
                    ("at_commit", "CONFLICT", 1)):
                repo = PinnedTransferRepository()
                original = repo.fence_raw
                repo.revoked_grant = grant
                repo.policy_race = race
                result, args = self.invoke(repo)
                self.assertEqual(result, (expected, None))
                self.assertEqual(args["execute"].call_count, calls)
                self.assertEqual(repo.fence_raw, original)
                self.assertEqual(repo.raw, b"old")
                self.assertEqual(repo.policy["binding"][grant], [])

    def test_denials(self):
        for kind, expected in (("transfer", "HOLD_TRANSFER_AUTHORITY"),
                               ("publish", "HOLD_RECIPIENT_AUTHORITY"),
                               ("missing", "HOLD_POLICY_UNVERIFIED"),
                               ("stale", "HOLD_POLICY_UNVERIFIED"),
                               ("overlap", "HOLD_POLICY_UNVERIFIED")):
            repo = PinnedTransferRepository()
            original = repo.fence_raw
            overrides = {}
            if kind in ("transfer", "publish"):
                repo.policy["binding"][kind] = []
            elif kind == "missing":
                overrides["policy_path"] = "missing.json"
            elif kind == "stale":
                overrides["expected_head"] = "9"*40
            else:
                repo.policy["fence_path"] = "policy.json"
            result, args = self.invoke(repo, **overrides)
            self.assertEqual(result, (expected, None))
            args["execute"].assert_not_called()
            self.assertEqual(repo.fence_raw, original)
            self.assertEqual(repo.raw, b"old")


class GenerationRepository(PinnedRepository):
    def __init__(self):
        import json
        super().__init__()
        self.policy.update(schema_version=2, generation_path="generation.json")
        self.generation_raw = json.dumps(dict(schema_version=1,
            object_id="test.object", generation=41, blob=git_blob_sha(self.raw))).encode()

    def read(self, repo, suffix):
        result = super().read(repo, suffix)
        if suffix == "/git/trees/"+"3"*40:
            result["tree"].append(dict(path="generation.json", type="blob",
                mode="100644", sha=git_blob_sha(self.generation_raw)))
        return result

    def read_blob(self, repo, oid):
        if oid == git_blob_sha(self.generation_raw):
            return self.generation_raw
        return super().read_blob(repo, oid)

    def execute(self, query, variables):
        import base64
        self.calls += 1
        if self.policy_race == "at_commit":
            self.revoke()
        if self.race == "at_commit":
            self.transfer()
        request = variables["input"]
        if request["expectedHeadOid"] != self.head:
            return dict(errors=[dict(type="STALE_DATA", path=["createCommitOnBranch"])])
        changes = {item["path"]:base64.b64decode(item["contents"])
                   for item in request["fileChanges"]["additions"]}
        if set(changes) != {"generation.json", "object.bin"}:
            raise AssertionError("non-atomic request")
        self.raw, self.generation_raw = changes["object.bin"], changes["generation.json"]
        self.head = "4"*40
        if self.race == "lost_response":
            raise OSError("lost response")
        return dict(data=dict(createCommitOnBranch=dict(commit=dict(oid=self.head))))


class GenerationPublicationTests(unittest.TestCase):
    def invoke(self, repo, generation=42, raw=b"new", **overrides):
        from fc_federated_publication import reconcile_generation_pinned
        args = dict(candidate=dict(schema_version=1, object_id="test.object",
                    generation=generation, blob=git_blob_sha(raw)), candidate_raw=raw,
                    policy_path="policy.json", authenticated_writer=FLEET[1],
                    presented=repo.fence, expected_head="1"*40, message="atomic",
                    read=Mock(wraps=repo.read), read_blob=Mock(wraps=repo.read_blob),
                    execute=Mock(wraps=repo.execute), freshness_verified=True)
        args.update(overrides)
        return reconcile_generation_pinned(**args), args

    def test_advance(self):
        import json
        for raw in (b"old", b"new"):
            for race in (None, "lost_response"):
                repo = GenerationRepository()
                repo.race = race
                result, args = self.invoke(repo, raw=raw)
                self.assertEqual(result, ("CONTENT_CONVERGED",None) if race else ("COMMITTED","4"*40))
                self.assertEqual(repo.raw, raw)
                self.assertEqual(json.loads(repo.generation_raw), args["candidate"])
                args["execute"].assert_called_once()
                self.assertEqual(args["execute"].call_args.args[1]["input"]["expectedHeadOid"], "1"*40)

    def test_no_advance(self):
        for generation, raw, expected in ((40,b"old","ROLLBACK"),(40,b"new","ROLLBACK"),
                (41,b"old","UNCHANGED"),(41,b"new","CONFLICT")):
            repo = GenerationRepository()
            original = repo.generation_raw
            result, args = self.invoke(repo, generation, raw)
            self.assertEqual(result, (expected,None))
            args["execute"].assert_not_called()
            self.assertEqual(repo.raw,b"old")
            self.assertEqual(repo.generation_raw,original)

    def test_races(self):
        for field, race, expected, calls in (
                ("policy_race","after_policy","HOLD_STALE_FENCE",0),
                ("policy_race","at_commit","CONFLICT",1),
                ("race","after_fence","HOLD_GENERATION_UNVERIFIED",0),
                ("race","at_commit","CONFLICT",1)):
            repo = GenerationRepository()
            original = repo.generation_raw
            setattr(repo,field,race)
            result,args = self.invoke(repo)
            self.assertEqual(result,(expected,None))
            self.assertEqual(args["execute"].call_count,calls)
            self.assertEqual(repo.raw,b"old")
            self.assertEqual(repo.generation_raw,original)

    def test_denials(self):
        for overrides, expected in (
                (dict(authenticated_writer=FLEET[2]),"HOLD_PUBLICATION_AUTHORITY"),
                (dict(freshness_verified=1),"HOLD_FRESHNESS"),
                (dict(presented={}),"HOLD_STALE_FENCE"),
                (dict(candidate_raw=b"tampered"),"HOLD_CONTENT_IDENTITY"),
                (dict(policy_path="missing.json"),"HOLD_POLICY_UNVERIFIED")):
            repo = GenerationRepository()
            original = repo.generation_raw
            result,args = self.invoke(repo,**overrides)
            self.assertEqual(result,(expected,None))
            args["execute"].assert_not_called()
            self.assertEqual(repo.raw,b"old")
            self.assertEqual(repo.generation_raw,original)


class GenerationTransferRepository(GenerationRepository):
    def __init__(self):
        super().__init__()
        self.policy["binding"]["publish"].append(FLEET[2])

    def execute(self, query, variables):
        from test_fc_fenced_publication import TransferRepository
        if self.policy_race == "at_commit":
            self.revoke()
        return TransferRepository.execute(self, query, variables)


class GenerationTransferTests(unittest.TestCase):
    def invoke(self, repo, **overrides):
        from fc_federated_publication import transfer_generation_pinned
        args = dict(policy_path="policy.json", authenticated_worker=HUB,
                    expected_head="1"*40, expected_fence=repo.fence,
                    new_writer=FLEET[2], message="V2 transfer",
                    read=Mock(wraps=repo.read), read_blob=Mock(wraps=repo.read_blob),
                    execute=Mock(wraps=repo.execute))
        args.update(overrides)
        return transfer_generation_pinned(**args), args

    def test_transfer_and_old_writer_denial(self):
        import json
        from fc_writer_fence import fence_matches
        for race in (None, "lost_response"):
            repo = GenerationTransferRepository()
            original = repo.generation_raw
            old = dict(repo.fence)
            repo.race = race
            result, args = self.invoke(repo)
            self.assertEqual(result, ("CONTENT_CONVERGED",None) if race else ("COMMITTED","4"*40))
            current = json.loads(repo.fence_raw)
            self.assertEqual(current, dict(old,epoch=42,writer=FLEET[2]))
            self.assertFalse(fence_matches(current,old,"test.object",FLEET[1]))
            self.assertTrue(fence_matches(current,current,"test.object",FLEET[2]))
            self.assertEqual(repo.generation_raw,original)
            self.assertEqual(repo.raw,b"old")
            args["execute"].assert_called_once()
            repo.race = None
            result, publish = GenerationPublicationTests().invoke(
                repo, expected_head=repo.head, presented=old)
            self.assertEqual(result,("HOLD_STALE_FENCE",None))
            publish["execute"].assert_not_called()

    def test_denials(self):
        for kind, expected in (
                ("transfer","HOLD_TRANSFER_AUTHORITY"),
                ("recipient","HOLD_RECIPIENT_AUTHORITY"),
                ("generation","HOLD_GENERATION_UNVERIFIED"),
                ("legacy","HOLD"),
                ("stale","HOLD"),
                ("fence","HOLD_STALE_FENCE")):
            repo = GenerationTransferRepository()
            overrides = {}
            if kind == "transfer":
                overrides["authenticated_worker"] = FLEET[1]
            elif kind == "recipient":
                overrides["new_writer"] = FLEET[3]
            elif kind == "generation":
                repo.generation_raw = b"{}"
            elif kind == "legacy":
                del repo.policy["schema_version"]
                del repo.policy["generation_path"]
            elif kind == "stale":
                overrides["expected_head"] = "9"*40
            else:
                overrides["expected_fence"] = dict(repo.fence,epoch=40)
            original = repo.generation_raw
            fence = repo.fence_raw
            result,args = self.invoke(repo,**overrides)
            self.assertEqual(result,(expected,None))
            args["execute"].assert_not_called()
            self.assertEqual(repo.generation_raw,original)
            self.assertEqual(repo.fence_raw,fence)
            self.assertEqual(repo.raw,b"old")

    def test_races(self):
        for field,race,expected,calls in (
                ("policy_race","after_policy","HOLD_GENERATION_UNVERIFIED",0),
                ("policy_race","at_commit","CONFLICT",1),
                ("race","at_commit","CONFLICT",1)):
            repo = GenerationTransferRepository()
            original = repo.generation_raw
            setattr(repo,field,race)
            result,args = self.invoke(repo)
            self.assertEqual(result,(expected,None))
            self.assertEqual(args["execute"].call_count,calls)
            self.assertEqual(repo.generation_raw,original)
            self.assertEqual(repo.raw,b"old")


class GenerationLifecycleRepository(GenerationTransferRepository):
    def execute(self, query, variables):
        import base64
        self.calls += 1
        request = variables["input"]
        if request["expectedHeadOid"] != self.head:
            return dict(errors=[dict(type="STALE_DATA",path=["createCommitOnBranch"])])
        changes = {item["path"]:base64.b64decode(item["contents"])
                   for item in request["fileChanges"]["additions"]}
        if set(changes) == {"fence.json"}:
            self.fence_raw = changes["fence.json"]
        elif set(changes) == {"generation.json","object.bin"}:
            self.raw, self.generation_raw = changes["object.bin"], changes["generation.json"]
        else:
            raise AssertionError("unexpected transaction paths")
        self.head = format(self.calls+16,"040x")
        return dict(data=dict(createCommitOnBranch=dict(commit=dict(oid=self.head))))


class GenerationLifecycleTests(unittest.TestCase):
    def test_publish_transfer_publish(self):
        import json
        for second_raw in (b"new", b"newer"):
            repo = GenerationLifecycleRepository()
            publish = GenerationPublicationTests()
            transfer = GenerationTransferTests()
            old = dict(repo.fence)
            result,args = publish.invoke(repo)
            self.assertEqual(result,("COMMITTED",repo.head))
            self.assertEqual(json.loads(repo.generation_raw)["generation"],42)
            self.assertEqual(repo.raw,b"new")
            first_head = repo.head
            original = repo.generation_raw
            result,args = transfer.invoke(repo,expected_head=first_head)
            self.assertEqual(result,("COMMITTED",repo.head))
            self.assertNotEqual(repo.head,first_head)
            self.assertEqual(repo.generation_raw,original)
            self.assertEqual(repo.raw,b"new")
            current = json.loads(repo.fence_raw)
            self.assertEqual(current,dict(old,epoch=42,writer=FLEET[2]))
            result,args = publish.invoke(repo,generation=43,raw=second_raw,
                expected_head=repo.head,presented=old)
            self.assertEqual(result,("HOLD_STALE_FENCE",None))
            args["execute"].assert_not_called()
            result,args = publish.invoke(repo,generation=41,raw=second_raw,
                expected_head=repo.head,presented=current,authenticated_writer=FLEET[2])
            self.assertEqual(result,("ROLLBACK",None))
            args["execute"].assert_not_called()
            transfer_head = repo.head
            result,args = publish.invoke(repo,generation=43,raw=second_raw,
                expected_head=transfer_head,presented=current,authenticated_writer=FLEET[2])
            self.assertEqual(result,("COMMITTED",repo.head))
            self.assertNotEqual(repo.head,transfer_head)
            self.assertEqual(repo.raw,second_raw)
            self.assertEqual(json.loads(repo.generation_raw),args["candidate"])
            self.assertEqual(json.loads(repo.fence_raw),current)
            self.assertEqual(repo.calls,3)


if __name__ == "__main__":
    unittest.main()
