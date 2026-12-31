import unittest
from fc_work_lease import validate_work, work_id, validate_lease
from fc_federated_identity import HUB, parse_fleet
import json
from unittest.mock import patch

# Keep the race scenarios independent of the number of deployed nodes.
FLEET = parse_fleet(json.dumps([HUB, HUB+"East", HUB+"West", HUB+"North"]))
fixture = patch("fc_federated_identity.FLEET", FLEET)


def setUpModule():
    fixture.start()


def tearDownModule():
    fixture.stop()


class WorkLeaseTests(unittest.TestCase):
    def setUp(self):
        self.work = dict(schema_version=1, source="gattomarcomix/FloppyC",
                         source_sha="a"*40, gate="R3", config_digest="b"*64)
        self.lease = dict(schema_version=1, work_id=work_id(self.work),
                          worker=FLEET[0], epoch=1, attempt=1,
                          expires_at=100, state="CLAIMED", run_id=None)

    def test_identity(self):
        self.assertEqual(work_id(self.work), work_id(dict(reversed(list(self.work.items())))))
        self.assertEqual(len(work_id(self.work)), 64)
        for key, value in (("source_sha", "c"*40), ("gate", "SAN"),
                           ("gate", "PERF"), ("config_digest", "d"*64)):
            with self.subTest(key=key, value=value):
                self.assertNotEqual(work_id(self.work), work_id(dict(self.work, **{key:value})))
        self.assertIsNot(validate_work(self.work), self.work)

    def test_invalid_work(self):
        for key, values in {
            "schema_version": [True, 1.0, 2, "1"],
            "source": ["other/FloppyC", None, "gattomarcomix/floppyc"],
            "source_sha": ["a"*39, "A"*40, "g"*40, None],
            "gate": ["r3", "OTHER", None],
            "config_digest": ["b"*63, "B"*64, "g"*64, None],
        }.items():
            for value in values:
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    work_id(dict(self.work, **{key:value}))
        for key in self.work:
            bad = dict(self.work)
            del bad[key]
            with self.subTest(missing=key), self.assertRaises(ValueError):
                validate_work(bad)
        with self.assertRaises(ValueError):
            validate_work(dict(self.work, extra=True))

    def test_valid_leases(self):
        for worker in FLEET:
            for state, run in (("CLAIMED", None), ("DISPATCH_UNKNOWN", None),
                               ("RUN_BOUND", 42), ("TERMINAL", 42)):
                lease = dict(self.lease, worker=worker, state=state, run_id=run)
                with self.subTest(worker=worker, state=state):
                    self.assertEqual(validate_lease(lease, self.work), lease)
                    self.assertIsNot(validate_lease(lease, self.work), lease)

    def test_invalid_lease(self):
        for key, values in {
            "schema_version": [True, 1.0, 2],
            "work_id": ["0"*64, None],
            "worker": ["unknown", None, "FloppyCert"],
            "epoch": [0, -1, True, 1.0, "1"],
            "attempt": [0, -1, True, 1.0, "1"],
            "expires_at": [0, -1, True, 1.0, "1"],
            "state": ["UNKNOWN", None, []],
            "run_id": [1, True, 0],
        }.items():
            for value in values:
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    validate_lease(dict(self.lease, **{key:value}), self.work)
        for key in self.lease:
            bad = dict(self.lease)
            del bad[key]
            with self.subTest(missing=key), self.assertRaises(ValueError):
                validate_lease(bad, self.work)
        with self.assertRaises(ValueError):
            validate_lease(dict(self.lease, extra=True), self.work)

    def test_run_binding(self):
        for state in ("RUN_BOUND", "TERMINAL"):
            for run in (None, True, 0, -1, 1.0, "1"):
                with self.subTest(state=state, run=run), self.assertRaises(ValueError):
                    validate_lease(dict(self.lease, state=state, run_id=run), self.work)
        with self.assertRaises(ValueError):
            validate_lease(dict(self.lease, state="DISPATCH_UNKNOWN", run_id=42), self.work)
        with self.assertRaises(ValueError):
            validate_lease(self.lease, dict(self.work, gate="SAN"))



class TransitionTests(unittest.TestCase):
    setUp = WorkLeaseTests.setUp
    def propose(self, lease, target, **overrides):
        from fc_work_lease import transition_lease
        args = dict(worker=lease["worker"], epoch=lease["epoch"],
                    attempt=lease["attempt"], now=99, target=target,
                    run_id=None, evidence_verified=False)
        args.update(overrides)
        return transition_lease(lease, self.work, **args)

    def test_transition_matrix(self):
        from fc_work_lease import STATES
        allowed = {("CLAIMED", "DISPATCH_UNKNOWN"),
                   ("DISPATCH_UNKNOWN", "RUN_BOUND"),
                   ("RUN_BOUND", "TERMINAL")}
        for state in STATES:
            for target in STATES:
                lease = dict(self.lease, state=state,
                             run_id=42 if state in ("RUN_BOUND", "TERMINAL") else None)
                before = dict(lease)
                args = dict(run_id=42 if target in ("RUN_BOUND", "TERMINAL") else None,
                            evidence_verified=True)
                with self.subTest(state=state, target=target):
                    if (state, target) in allowed:
                        result = self.propose(lease, target, **args)
                        self.assertEqual(result, dict(before, state=target, run_id=args["run_id"]))
                        self.assertIsNot(result, lease)
                    else:
                        with self.assertRaises(ValueError):
                            self.propose(lease, target, **args)
                    self.assertEqual(lease, before)

    def test_expiry(self):
        for now in (100, 101):
            with self.subTest(now=now), self.assertRaises(ValueError):
                self.propose(self.lease, "DISPATCH_UNKNOWN", now=now)
        unknown = self.propose(self.lease, "DISPATCH_UNKNOWN")
        bound = self.propose(unknown, "RUN_BOUND", now=101, run_id=42,
                             evidence_verified=True)
        self.assertEqual(self.propose(bound, "TERMINAL", now=102, run_id=42,
                                     evidence_verified=True)["state"], "TERMINAL")

    def test_stale_and_invalid_inputs(self):
        for key, values in {
            "worker": [FLEET[1], None],
            "epoch": [0, 2, True, 1.0],
            "attempt": [0, 2, True, 1.0],
            "now": [0, -1, True, 99.0, None],
            "target": [None, [], "OTHER"],
            "run_id": [42, True],
        }.items():
            for value in values:
                args = dict(target="DISPATCH_UNKNOWN")
                args[key] = value
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    self.propose(self.lease, **args)

    def test_evidence(self):
        unknown = self.propose(self.lease, "DISPATCH_UNKNOWN")
        bound = self.propose(unknown, "RUN_BOUND", run_id=42, evidence_verified=True)
        for lease, target in ((unknown, "RUN_BOUND"), (bound, "TERMINAL")):
            for evidence in (False, None, 1, "true"):
                with self.subTest(target=target, evidence=evidence), self.assertRaises(ValueError):
                    self.propose(lease, target, run_id=42, evidence_verified=evidence)
            for run in (None, True, 0, -1, 42.0, "42"):
                with self.subTest(target=target, run=run), self.assertRaises(ValueError):
                    self.propose(lease, target, run_id=run, evidence_verified=True)
        with self.assertRaises(ValueError):
            self.propose(bound, "TERMINAL", run_id=43, evidence_verified=True)



class AcquisitionTests(unittest.TestCase):
    setUp = WorkLeaseTests.setUp

    def test_initial(self):
        from fc_work_lease import initial_lease
        self.assertEqual(initial_lease(self.work, FLEET[0], now=90, ttl=10), self.lease)
        for now, ttl in ((0, 10), (True, 10), (90, 0), (90, -1), (90, True), (90, 1.0)):
            with self.subTest(now=now, ttl=ttl), self.assertRaises(ValueError):
                initial_lease(self.work, FLEET[0], now=now, ttl=ttl)

    def test_acquisition_outcomes(self):
        from unittest.mock import patch, Mock
        from fc_work_lease import acquire_initial_lease
        from fc_blob_identity import git_blob_sha
        import json
        old, new, other = "a"*40, "b"*40, "c"*40
        raw = (json.dumps(self.lease, sort_keys=True, separators=(",", ":"))+"\n").encode("ascii")
        blob = git_blob_sha(raw)
        cases = [
            (("COMMITTED", new), (new, blob), "ACQUIRED"),
            (("COMMITTED", new), (other, blob), "HOLD_ACQUISITION_POSTFLIGHT"),
            (("COMMITTED", new), (new, other), "HOLD_ACQUISITION_POSTFLIGHT"),
            (("COMMITTED", old), None, "HOLD_COMMIT_IDENTITY"),
            (("COMMITTED", None), None, "HOLD_COMMIT_IDENTITY"),
            (("CONTENT_CONVERGED", None), None, "CONTENT_CONVERGED"),
            (("CONFLICT", None), None, "CONFLICT"),
            (("HOLD_PRECONDITION", None), None, "HOLD_PRECONDITION"),
            (("HOLD_POSTFLIGHT_UNVERIFIED", new), None, "HOLD_POSTFLIGHT_UNVERIFIED"),
        ]
        for outcome, observation, expected in cases:
            with self.subTest(expected=expected), patch("fc_remote_cas.remote_file_transaction", return_value=outcome) as cas, patch("fc_remote_cas.observe_remote_file", return_value=observation) as observe:
                read, execute = Mock(), Mock()
                result = acquire_initial_lease(self.work, worker=FLEET[0], now=90, ttl=10,
                                               expected_head=old, read=read, execute=execute,
                                               authority_verified=True)
                self.assertEqual(result, (expected, new if expected=="ACQUIRED" else None))
                cas.assert_called_once_with(FLEET[0], "main", "registry/work_leases/"+work_id(self.work)+".json",
                                            old, None, raw, "Acquire work lease "+work_id(self.work), read, execute)
                self.assertEqual(observe.call_count, int(observation is not None))

    def test_authority_and_transport(self):
        from unittest.mock import patch, Mock
        from fc_work_lease import acquire_initial_lease
        args = dict(worker=FLEET[0], now=90, ttl=10, expected_head="a"*40,
                    read=Mock(), execute=Mock())
        with patch("fc_remote_cas.remote_file_transaction") as cas:
            for authority in (False, None, 1, "true"):
                self.assertEqual(acquire_initial_lease(self.work, **args, authority_verified=authority),
                                 ("HOLD_AUTHORITY", None))
            cas.assert_not_called()
        with patch("fc_remote_cas.remote_file_transaction", side_effect=OSError):
            self.assertEqual(acquire_initial_lease(self.work, **args, authority_verified=True),
                             ("HOLD_ACQUISITION_UNVERIFIED", None))



class LeaseRepository:
    """Pinned immutable snapshots; only the transport is simulated."""
    def __init__(self):
        self.head = "1"*40
        self.snapshots = {self.head: None}
        self.calls = 0
        self.writes = 0
        self.before_commit = None
        self.lose_response = False

    def read(self, repo, suffix):
        from fc_blob_identity import git_blob_sha
        if repo != FLEET[0]:
            raise AssertionError(repo)
        if suffix == "/git/ref/heads/main":
            return dict(ref="refs/heads/main", object=dict(type="commit", sha=self.head))
        if suffix.startswith("/git/commits/"):
            head = suffix.rsplit("/", 1)[1]
            if head not in self.snapshots:
                raise AssertionError(head)
            return dict(sha=head, tree=dict(sha=head))
        if suffix.startswith("/git/trees/"):
            oid = suffix.rsplit("/", 1)[1]
            entries = []
            for head, item in self.snapshots.items():
                if oid == head:
                    if item is not None:
                        entries = [dict(path="registry", type="tree", mode="040000", sha="a"+head[1:])]
                    break
                if item is not None and oid == "a"+head[1:]:
                    entries = [dict(path="work_leases", type="tree", mode="040000", sha="b"+head[1:])]
                    break
                if item is not None and oid == "b"+head[1:]:
                    entries = [dict(path=item[0].rsplit("/",1)[1], type="blob",
                                    mode="100644", sha=git_blob_sha(item[1]))]
                    break
            else:
                raise AssertionError(oid)
            return dict(sha=oid, truncated=False, tree=entries)
        raise AssertionError(suffix)

    def execute(self, query, variables):
        import base64
        self.calls += 1
        hook, self.before_commit = self.before_commit, None
        if hook is not None:
            hook()
        request = variables["input"]
        if request["expectedHeadOid"] != self.head:
            return dict(errors=[dict(type="STALE_DATA", path=["createCommitOnBranch"])])
        if request["branch"] != dict(repositoryNameWithOwner=FLEET[0], branchName="main"):
            raise AssertionError(request["branch"])
        entry, = request["fileChanges"]["additions"]
        self.writes += 1
        self.head = format(self.writes+1, "040x")
        self.snapshots[self.head] = (entry["path"], base64.b64decode(entry["contents"]))
        if self.lose_response:
            raise OSError("lost response")
        return dict(data=dict(createCommitOnBranch=dict(commit=dict(oid=self.head))))


class AcquisitionIntegrationTests(unittest.TestCase):
    setUp = WorkLeaseTests.setUp

    def acquire(self, repo, worker, head="1"*40):
        from fc_work_lease import acquire_initial_lease
        return acquire_initial_lease(self.work, worker=worker, now=90, ttl=10,
                                     expected_head=head, read=repo.read, execute=repo.execute,
                                     authority_verified=True)

    def test_interleaved_contenders(self):
        import json
        for first, second in ((FLEET[1], FLEET[2]), (FLEET[2], FLEET[1])):
            repo = LeaseRepository()
            winner = []
            repo.before_commit = lambda: winner.append(self.acquire(repo, second))
            self.assertEqual(self.acquire(repo, first), ("CONFLICT", None))
            self.assertEqual(winner, [("ACQUIRED", repo.head)])
            self.assertEqual((repo.calls, repo.writes), (2, 1))
            self.assertEqual(json.loads(repo.snapshots[repo.head][1])["worker"], second)
            self.assertEqual(self.acquire(repo, first, repo.head), ("HOLD_PRECONDITION", None))
            self.assertEqual((repo.calls, repo.writes), (2, 1))

    def test_lost_response(self):
        repo = LeaseRepository()
        repo.lose_response = True
        self.assertEqual(self.acquire(repo, FLEET[1]), ("CONTENT_CONVERGED", None))
        self.assertEqual(self.acquire(repo, FLEET[2], repo.head), ("HOLD_PRECONDITION", None))
        self.assertEqual((repo.calls, repo.writes), (1, 1))



class PersistenceTests(unittest.TestCase):
    setUp = WorkLeaseTests.setUp

    def prepare(self):
        from fc_work_lease import acquire_initial_lease
        repo = LeaseRepository()
        result = acquire_initial_lease(self.work, worker=FLEET[0], now=90, ttl=10,
                                       expected_head=repo.head, read=repo.read,
                                       execute=repo.execute, authority_verified=True)
        self.assertEqual(result, ("ACQUIRED", repo.head))
        return repo

    def persist(self, repo, lease, target, **overrides):
        from fc_work_lease import persist_lease_transition
        from fc_blob_identity import git_blob_sha
        def read_blob(repository, oid):
            for item in repo.snapshots.values():
                if item is not None and git_blob_sha(item[1]) == oid:
                    return item[1]
            raise ValueError("missing blob")
        args = dict(worker=lease["worker"], epoch=lease["epoch"],
                    attempt=lease["attempt"], now=99, target=target,
                    expected_head=repo.head, read=repo.read, read_blob=read_blob,
                    execute=repo.execute, authority_verified=True)
        args.update(overrides)
        return persist_lease_transition(self.work, lease, **args)

    def test_full_lifecycle(self):
        import json
        repo = self.prepare()
        lease = self.lease
        for target, run in (("DISPATCH_UNKNOWN", None), ("RUN_BOUND", 42),
                            ("TERMINAL", 42)):
            self.assertEqual(self.persist(repo, lease, target, run_id=run,
                                          evidence_verified=True), ("TRANSITIONED", repo.head))
            lease = dict(lease, state=target, run_id=run)
            self.assertEqual(json.loads(repo.snapshots[repo.head][1]), lease)
        self.assertEqual((repo.calls, repo.writes), (4, 4))

    def test_lost_dispatch_transition_response(self):
        import json
        repo = self.prepare()
        repo.lose_response = True
        self.assertEqual(self.persist(repo, self.lease, "DISPATCH_UNKNOWN"),
                         ("CONTENT_CONVERGED", None))
        self.assertEqual(json.loads(repo.snapshots[repo.head][1])["state"], "DISPATCH_UNKNOWN")
        self.assertEqual(self.persist(repo, self.lease, "DISPATCH_UNKNOWN"),
                         ("HOLD_LEASE_PREIMAGE", None))
        self.assertEqual((repo.calls, repo.writes), (2, 2))

    def test_interleaved_transition(self):
        repo = self.prepare()
        winner = []
        repo.before_commit = lambda: winner.append(self.persist(repo, self.lease, "DISPATCH_UNKNOWN"))
        self.assertEqual(self.persist(repo, self.lease, "DISPATCH_UNKNOWN"), ("CONFLICT", None))
        self.assertEqual(winner, [("TRANSITIONED", repo.head)])
        self.assertEqual((repo.calls, repo.writes), (3, 2))

    def test_rejected_preimages(self):
        repo = self.prepare()
        for overrides, expected in (
            (dict(authority_verified=False), "HOLD_AUTHORITY"),
            (dict(epoch=2), "HOLD_TRANSITION_UNVERIFIED"),
            (dict(worker=FLEET[1]), "HOLD_TRANSITION_UNVERIFIED"),
            (dict(expected_head="1"*40), "HOLD_LEASE_PRECONDITION"),
            (dict(read_blob=lambda *args: b"tampered"), "HOLD_LEASE_PREIMAGE"),
        ):
            with self.subTest(expected=expected):
                self.assertEqual(self.persist(repo, self.lease, "DISPATCH_UNKNOWN", **overrides),
                                 (expected, None))
        self.assertEqual((repo.calls, repo.writes), (1, 1))



class RenewalTests(unittest.TestCase):
    setUp = WorkLeaseTests.setUp

    def renew(self, lease, **overrides):
        from fc_work_lease import renew_claim
        args = dict(worker=lease["worker"], epoch=lease["epoch"],
                    attempt=lease["attempt"], now=99, ttl=20)
        args.update(overrides)
        return renew_claim(lease, self.work, **args)

    def reclaim(self, lease, **overrides):
        from fc_work_lease import reclaim_expired_claim
        args = dict(worker=FLEET[1], now=100, ttl=20)
        args.update(overrides)
        return reclaim_expired_claim(lease, self.work, **args)

    def test_renewal(self):
        before = dict(self.lease)
        renewed = self.renew(self.lease)
        self.assertEqual(renewed, dict(before, expires_at=119))
        self.assertEqual(self.lease, before)
        for args in (dict(now=100), dict(now=101), dict(ttl=1),
                     dict(epoch=2), dict(epoch=True), dict(attempt=2),
                     dict(attempt=True), dict(worker=FLEET[1])):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.renew(self.lease, **args)

    def test_reclaim_and_fence(self):
        from fc_work_lease import transition_lease
        before = dict(self.lease)
        for worker in FLEET:
            with self.subTest(worker=worker):
                reclaimed = self.reclaim(self.lease, worker=worker)
                self.assertEqual(reclaimed, dict(before, worker=worker,
                                                 epoch=2, expires_at=120))
                self.assertEqual(self.lease, before)
                with self.assertRaises(ValueError):
                    transition_lease(reclaimed, self.work, worker=before["worker"],
                                     epoch=1, attempt=1, now=101,
                                     target="DISPATCH_UNKNOWN")
                self.assertEqual(transition_lease(reclaimed, self.work, worker=worker,
                                 epoch=2, attempt=1, now=101,
                                 target="DISPATCH_UNKNOWN")["state"], "DISPATCH_UNKNOWN")
                again = self.reclaim(reclaimed, worker=worker, now=120)
                self.assertEqual(again["epoch"], 3)
                self.assertEqual(again["attempt"], 1)
        with self.assertRaises(ValueError):
            self.reclaim(self.lease, now=99)

    def test_no_recovery_after_dispatch(self):
        for state, run in (("DISPATCH_UNKNOWN", None), ("RUN_BOUND", 42),
                           ("TERMINAL", 42)):
            lease = dict(self.lease, state=state, run_id=run)
            for now in (99, 100, 101):
                with self.subTest(state=state, now=now):
                    with self.assertRaises(ValueError):
                        self.renew(lease, now=now)
                    with self.assertRaises(ValueError):
                        self.reclaim(lease, now=now)

    def test_invalid_time_and_worker(self):
        for key in ("now", "ttl"):
            for value in (0, -1, True, 1.0, "100", None):
                with self.subTest(key=key, value=value):
                    with self.assertRaises(ValueError):
                        self.renew(self.lease, **{key:value})
                    with self.assertRaises(ValueError):
                        self.reclaim(self.lease, **{key:value})
        for worker in (None, "FloppyCert", FLEET[0].lower()):
            with self.subTest(worker=worker), self.assertRaises(ValueError):
                self.reclaim(self.lease, worker=worker)



class LifecyclePersistenceTests(unittest.TestCase):
    setUp = WorkLeaseTests.setUp
    prepare = PersistenceTests.prepare
    persist = PersistenceTests.persist

    def lifecycle(self, repo, operation, **overrides):
        from fc_work_lease import persist_claim_lifecycle
        from fc_blob_identity import git_blob_sha
        def read_blob(repository, oid):
            for item in repo.snapshots.values():
                if item is not None and git_blob_sha(item[1]) == oid:
                    return item[1]
            raise ValueError("missing blob")
        args = dict(operation=operation, worker=FLEET[0] if operation=="RENEW" else FLEET[1],
                    now=99 if operation=="RENEW" else 100, ttl=20,
                    expected_head=repo.head, read=repo.read, read_blob=read_blob,
                    execute=repo.execute, authority_verified=True)
        if operation == "RENEW":
            args.update(epoch=1, attempt=1)
        args.update(overrides)
        return persist_claim_lifecycle(self.work, self.lease, **args)

    def test_interleaved_lifecycle(self):
        import json
        for first, second in (("RENEW","RENEW"), ("RECLAIM","RECLAIM"),
                              ("RENEW","RECLAIM"), ("RECLAIM","RENEW")):
            with self.subTest(first=first, second=second):
                repo = self.prepare()
                winner = []
                repo.before_commit = lambda: winner.append(self.lifecycle(repo, second))
                self.assertEqual(self.lifecycle(repo, first), ("CONFLICT", None))
                expected = "RENEWED" if second=="RENEW" else "RECLAIMED"
                self.assertEqual(winner, [(expected, repo.head)])
                lease = json.loads(repo.snapshots[repo.head][1])
                self.assertEqual(lease, dict(self.lease, epoch=1 if second=="RENEW" else 2,
                    worker=FLEET[0] if second=="RENEW" else FLEET[1],
                    expires_at=119 if second=="RENEW" else 120))
                self.assertEqual((repo.calls, repo.writes), (3, 2))

    def test_reclaim_vs_dispatch(self):
        for dispatch_wins in (True, False):
            with self.subTest(dispatch_wins=dispatch_wins):
                repo = self.prepare()
                winner = []
                dispatch = lambda: self.persist(repo, self.lease, "DISPATCH_UNKNOWN")
                reclaim = lambda: self.lifecycle(repo, "RECLAIM")
                first, second = (reclaim, dispatch) if dispatch_wins else (dispatch, reclaim)
                repo.before_commit = lambda: winner.append(second())
                self.assertEqual(first(), ("CONFLICT", None))
                self.assertEqual(winner, [("TRANSITIONED" if dispatch_wins else "RECLAIMED", repo.head)])
                self.assertEqual((repo.calls, repo.writes), (3, 2))

    def test_lost_lifecycle_response(self):
        for operation in ("RENEW", "RECLAIM"):
            with self.subTest(operation=operation):
                repo = self.prepare()
                repo.lose_response = True
                self.assertEqual(self.lifecycle(repo, operation), ("CONTENT_CONVERGED", None))
                self.assertEqual(self.lifecycle(repo, operation), ("HOLD_LEASE_PREIMAGE", None))
                self.assertEqual((repo.calls, repo.writes), (2, 2))

if __name__ == "__main__":
    unittest.main()
