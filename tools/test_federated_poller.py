"""FC-001 regression tests. No network or credentials required."""
import os
import base64
import json
import unittest
from unittest.mock import patch

import federated_poller as p

SHA = "a" * 40
RUN = dict(id=45, run_attempt=1, head_branch="main", status="completed",
           conclusion="failure", display_title="R3 SHA " + SHA)
JOB = dict(run_id=45, name="private-pilot", runner_id=0, steps=[],
           status="completed", conclusion="failure")


class PollerTest(unittest.TestCase):
    def test_new(self):
        self.assertEqual(p.decision([], ""), ("NEW", None))

    def test_history(self):
        for changes, expected in [
            (dict(status="queued"), "ACTIVE_OR_UNKNOWN"),
            (dict(status="in_progress"), "ACTIVE_OR_UNKNOWN"),
            (dict(status=None), "ACTIVE_OR_UNKNOWN"),
            (dict(conclusion="success"), "SUCCESS_RECORDED"),
            (dict(conclusion="cancelled"), "REVIEW_OR_RETRY_LIMIT"),
            (dict(run_attempt=2), "REVIEW_OR_RETRY_LIMIT"),
            (dict(head_branch="dev"), "REVIEW_OR_RETRY_LIMIT"),
        ]:
            with self.subTest(changes=changes):
                self.assertEqual(p.decision([RUN | changes], ""), (expected, None))

    def test_multiple(self):
        self.assertIsNone(p.decision([RUN, RUN | dict(id=46)], "")[1])

    def test_failure_evidence(self):
        for changes in [dict(steps=[{"name": "build"}]), dict(steps=None),
                        dict(runner_id=23), dict(name="other"), dict(run_id=1)]:
            with patch.object(p, "api", return_value=dict(total_count=1, jobs=[JOB | changes])):
                self.assertIsNone(p.decision([RUN], "")[1])

    def test_no_jobs(self):
        with patch.object(p, "api", return_value=dict(total_count=0, jobs=[])):
            self.assertIsNone(p.decision([RUN], "")[1])

    def simulate(self, live, expected_posts=4):
        branches = [
            dict(name="plan/001-c-abi-ffi", commit=dict(sha="a" * 40)),
            dict(name="plan/001-c-d007", commit=dict(sha="b" * 40)),
            dict(name="plan/001-d-certification", commit=dict(sha="c" * 40)),
            dict(name="plan/001-d-d024", commit=dict(sha="d" * 40)),
        ]
        posts = []

        def api(method, url, token, body=None):
            if method == "POST":
                posts.append((url, body))
                return {}
            if "/contents/registry/fc011_requests.json?ref=main" in url:
                return {"content": base64.b64encode(json.dumps({"requests": []}).encode()).decode()}
            if "/attempts/1/jobs" in url:
                return dict(total_count=1, jobs=[JOB])
            return live

        registry = {"generation": 1, "plans": {}}
        with patch.dict(os.environ, FLOPPYC_REPO_TOKEN="mock", GITHUB_TOKEN="mock"), \
                patch.object(p, "DEST", p.HUB + "-C"), \
                patch.object(p, "load_registry", return_value=registry), \
                patch.object(p, "pages", side_effect=[branches, [], [], [], [RUN], [], [], [], [], []]), \
                patch.object(p, "fc010_scan", create=True), \
                patch.object(p.time, "sleep"), patch.object(p, "api", side_effect=api), \
                patch("builtins.print"):
            p.main()
        self.assertEqual(len(posts), expected_posts)
        return posts

    def test_retry_and_budget(self):
        posts = self.simulate(RUN)
        self.assertTrue(posts[0][0].endswith("/45/rerun-failed-jobs"))
        self.assertEqual([body["inputs"]["source_sha"] for _, body in posts[1:]],
                         [c * 40 for c in "bcd"])

    def test_alignment_uses_only_explicit_designations(self):
        self.assertIsNone(p.line_designation("line/1-core", {}))
        designated = {
            "plan/001-a-linear": {"sha": SHA, "lines": ["1", "2"]},
            "plan/001-b-jsonb100": {"sha": "b" * 40, "lines": ["3", "4"]},
        }
        self.assertEqual(p.line_designation("line/1-core", designated), ("plan/001-a-linear", SHA))
        self.assertEqual(p.line_designation("line/4-runtime", designated), ("plan/001-b-jsonb100", "b" * 40))
        self.assertIsNone(p.line_designation("line/5-posix", designated))
        self.assertIsNone(p.line_designation("plan/001-a-linear", designated))

    def test_configured_routes(self):
        node = p.HUB + "-East"
        routes = p.parse_routes(json.dumps(dict.fromkeys("ABC", node)), (p.HUB, node))
        with patch.object(p, "ROUTES", routes):
            for branch in ("line/1-core", "line/3-runtime", "plan/001-d-certification"):
                self.assertEqual(p.owner(branch), node)
            self.assertEqual(p.owner("line/0-main"), p.HUB)

    def test_invalid_routes(self):
        for raw in ('{}', 'null', '{"A":"x","A":"x","B":"x","C":"x"}',
                    '{"A":"x","B":"x","C":"outside"}'):
            with self.assertRaises(ValueError):
                p.parse_routes(raw, ("x",))

    def test_routes(self):
        for name, suffix in [('line/1-core','-A'), ('line/3-runtime','-B'), ('plan/001-d-certification','-C'), ('ci/group-b-platform-native','-B'), ('line/0-main','')]:
            self.assertEqual(p.owner(name), p.ROUTES[suffix[1:]] if suffix else p.HUB)

    def test_stale(self):
        self.assertTrue(all(body for _, body in self.simulate(RUN | dict(run_attempt=2), expected_posts=3)))


class LeaderContentionTest(unittest.TestCase):
    def test_acquisition_conflict_never_grants_authority(self):
        from fc_r5_leader import Leader, initial, HUB
        from urllib.error import HTTPError
        from unittest.mock import Mock
        db = Mock()
        db.read.return_value = ("old", initial(), 100)
        db.cas.side_effect = HTTPError("https://api.github.com", 409, "Conflict", {}, None)
        leader = Leader(db, HUB, "1:1")
        self.assertFalse(leader.tick())
        self.assertIsNone(leader.epoch)
        db.cas.assert_called_once()

    def test_non_conflict_is_not_swallowed(self):
        from fc_r5_leader import Leader, initial, HUB
        from urllib.error import HTTPError
        from unittest.mock import Mock
        db = Mock()
        db.read.return_value = ("old", initial(), 100)
        db.cas.side_effect = HTTPError("https://api.github.com", 403, "Forbidden", {}, None)
        leader = Leader(db, HUB, "1:1")
        with self.assertRaises(HTTPError):
            leader.tick()
        self.assertIsNone(leader.epoch)


if __name__ == "__main__":
    from test_fc_r5_events import Events
    unittest.main()
