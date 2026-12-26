"""Offline regression tests for remote conditional commits."""
import base64
import unittest
from unittest.mock import Mock
from fc_remote_cas import commit_file_cas


class RemoteCASTests(unittest.TestCase):
    def setUp(self):
        self.args = ("gattomarcomix/FloppyCert", "main", "config/shared.json",
                     "a"*40, b"\x00approved\xff", "CAS test")

    def test_exact_conditional_commit(self):
        execute = Mock(return_value={"data": {"createCommitOnBranch": {"commit": {"oid": "b"*40}}}})
        self.assertEqual(commit_file_cas(*self.args, execute), "b"*40)
        execute.assert_called_once()
        query, variables = execute.call_args.args
        self.assertIn("createCommitOnBranch", query)
        self.assertEqual(variables["input"], {
            "branch": {"repositoryNameWithOwner": self.args[0], "branchName": "main"},
            "expectedHeadOid": "a"*40,
            "message": {"headline": "CAS test"},
            "fileChanges": {"additions": [{"path": self.args[2],
                "contents": base64.b64encode(self.args[4]).decode("ascii")}]}})

    def test_conflict_and_malformed_response_no_retry(self):
        for result in (None, [], {}, {"errors": [{"message": "stale head"}]},
                       {"data": []}, {"data": {"createCommitOnBranch": []}},
                       {"data": {"createCommitOnBranch": {"commit": {"oid": "main"}}}},
                       {"errors": [{"message": "partial"}], "data": {"createCommitOnBranch": {"commit": {"oid": "b"*40}}}}):
            with self.subTest(result=result):
                execute = Mock(return_value=result)
                self.assertIsNone(commit_file_cas(*self.args, execute))
                execute.assert_called_once()

    def test_transport_uncertainty_propagates(self):
        execute = Mock(side_effect=TimeoutError("unknown commit outcome"))
        with self.assertRaises(TimeoutError):
            commit_file_cas(*self.args, execute)
        execute.assert_called_once()

    def test_invalid_inputs_before_transport(self):
        for index, value in ((0, "bad"), (1, ""), (1, "refs/heads/main"),
                             (1, "other"), (2, "../secret"), (2, "/absolute"),
                             (2, "config//file"), (2, "config/\nfile"),
                             (3, None), (3, "main"), (4, "text"), (5, "")):
            args = list(self.args)
            args[index] = value
            execute = Mock()
            with self.subTest(index=index, value=value):
                with self.assertRaises(ValueError):
                    commit_file_cas(*args, execute)
                execute.assert_not_called()



class TransportOutcomeTests(unittest.TestCase):
    def test_classification(self):
        from fc_remote_cas import classify_commit_response
        success = {"data": {"createCommitOnBranch": {"commit": {"oid": "b"*40}}}}
        self.assertEqual(classify_commit_response(success), ("COMMITTED", "b"*40))
        conflict = {"errors": [{"type": "STALE_DATA", "path": ["createCommitOnBranch"]}]}
        self.assertEqual(classify_commit_response(conflict), ("CONFLICT", None))
        for result in (None, {}, {"errors": [{"message": "stale head"}]},
                       {"errors": conflict["errors"], "data": success["data"]},
                       {"errors": [{"type": "STALE_DATA", "path": ["other"]}]}):
            self.assertEqual(classify_commit_response(result), ("UNKNOWN", None))

    def test_authenticated_single_attempt(self):
        import json
        import urllib.request
        from unittest.mock import patch, MagicMock
        from fc_remote_cas import graphql_execute
        response = MagicMock()
        response.status = 200
        response.read.return_value = b'{"data":{}}'
        opener = MagicMock()
        opener.open.return_value.__enter__.return_value = response
        with patch("urllib.request.build_opener", return_value=opener) as build:
            self.assertEqual(graphql_execute("test-token", "query", {"x": 1}), {"data": {}})
        opener.open.assert_called_once()
        request = opener.open.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.github.com/graphql")
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Authorization"), "Bearer test-token")
        self.assertEqual(json.loads(request.data), {"query": "query", "variables": {"x": 1}})
        self.assertEqual(opener.open.call_args.kwargs["timeout"], 30)
        self.assertIsNone(build.call_args.args[0].redirect_request(None, None, 302, "", {}, "https://other.invalid"))
        opener.open.return_value.__exit__.assert_called_once()

    def test_transport_failure_no_retry(self):
        from unittest.mock import patch, MagicMock
        from fc_remote_cas import graphql_execute
        opener = MagicMock()
        opener.open.side_effect = TimeoutError("test-token")
        with patch("urllib.request.build_opener", return_value=opener):
            with self.assertRaisesRegex(RuntimeError, "^REMOTE_CAS_OUTCOME_UNKNOWN$"):
                graphql_execute("test-token", "query", {})
        opener.open.assert_called_once()

    def test_invalid_token_before_network(self):
        from unittest.mock import patch
        from fc_remote_cas import graphql_execute
        with patch("urllib.request.build_opener") as build:
            for token in (None, "", "a b", "a\n", "é"):
                with self.assertRaises(ValueError):
                    graphql_execute(token, "query", {})
            build.assert_not_called()



class ReconciliationTests(unittest.TestCase):
    def test_outcomes(self):
        from fc_remote_cas import reconcile_uncertain_write as reconcile
        a,b,c,d = ("a"*40,"b"*40,"c"*40,"d"*40)
        self.assertEqual(reconcile(a,b,c,d,c), "CONTENT_CONVERGED")
        self.assertEqual(reconcile(a,b,c,a,b), "HOLD_UNCHANGED_HEAD")
        self.assertEqual(reconcile(a,b,c,d,b), "HOLD_HEAD_ADVANCED")
        self.assertEqual(reconcile(a,b,c,a,c), "HOLD_INCONSISTENT_OBSERVATION")
        self.assertEqual(reconcile(a,None,c,a,None), "HOLD_UNCHANGED_HEAD")
        with self.assertRaises(ValueError):
            reconcile("main",b,c,d,c)

    def test_pinned_observation(self):
        from fc_remote_cas import observe_remote_file
        a,b,c,d = ("a"*40,"b"*40,"c"*40,"d"*40)
        repo = "gattomarcomix/FloppyCert"
        responses = [
            {"ref":"refs/heads/main","object":{"type":"commit","sha":a}},
            {"sha":a,"tree":{"sha":b}},
            {"sha":b,"truncated":False,"tree":[{"path":"config","type":"tree","mode":"040000","sha":c}]},
            {"sha":c,"truncated":False,"tree":[{"path":"file","type":"blob","mode":"100644","sha":d}]},
        ]
        read = Mock(side_effect=responses)
        self.assertEqual(observe_remote_file(repo,"main","config/file",read),(a,d))
        self.assertEqual([x.args for x in read.call_args_list], [
            (repo,"/git/ref/heads/main"),(repo,"/git/commits/"+a),
            (repo,"/git/trees/"+b),(repo,"/git/trees/"+c)])
        responses[-1] = {"sha":c,"truncated":False,"tree":[]}
        self.assertEqual(observe_remote_file(repo,"main","config/file",Mock(side_effect=responses)),(a,None))
        responses[-1]["truncated"] = True
        with self.assertRaisesRegex(ValueError,"REMOTE_CAS_INCOMPLETE_TREE"):
            observe_remote_file(repo,"main","config/file",Mock(side_effect=responses))
        responses[-1] = {"sha":c,"truncated":False,"tree":[{"path":"file","type":"blob","mode":"120000","sha":d}]}
        with self.assertRaisesRegex(ValueError,"REMOTE_CAS_INVALID_FILE_TYPE"):
            observe_remote_file(repo,"main","config/file",Mock(side_effect=responses))
        with self.assertRaises(OSError):
            observe_remote_file(repo,"main","config/file",Mock(side_effect=OSError("offline")))



class TransactionTests(unittest.TestCase):
    def test_transaction_matrix(self):
        from unittest.mock import patch
        from fc_remote_cas import remote_file_transaction
        from fc_blob_identity import git_blob_sha
        a,b,c = "a"*40,"b"*40,"c"*40
        raw = b"approved"
        desired = git_blob_sha(raw)
        success = {"data":{"createCommitOnBranch":{"commit":{"oid":c}}}}
        conflict = {"errors":[{"type":"STALE_DATA","path":["createCommitOnBranch"]}]}
        cases = [
            ("commit",b,[(a,b),(c,desired)],success,("COMMITTED",c),1),
            ("aligned",desired,[(a,desired)],success,("ALREADY_ALIGNED",None),0),
            ("stale",b,[(c,b)],success,("HOLD_PRECONDITION",None),0),
            ("preimage",b,[(a,desired)],success,("HOLD_PRECONDITION",None),0),
            ("conflict",b,[(a,b)],conflict,("CONFLICT",None),1),
            ("timeout converged",b,[(a,b),(c,desired)],TimeoutError(),("CONTENT_CONVERGED",None),1),
            ("timeout unchanged",b,[(a,b),(a,b)],TimeoutError(),("HOLD_UNCHANGED_HEAD",None),1),
            ("timeout advanced",b,[(a,b),(c,b)],TimeoutError(),("HOLD_HEAD_ADVANCED",None),1),
            ("malformed",b,[(a,b),(c,desired)],{},("CONTENT_CONVERGED",None),1),
            ("drift",b,[(a,b),(c,b)],success,("HOLD_POSTFLIGHT_DRIFT",c),1),
            ("unverified",b,[(a,b),OSError()],success,("HOLD_POSTFLIGHT_UNVERIFIED",c),1),
            ("unknown unverified",b,[(a,b),OSError()],TimeoutError(),("HOLD_POSTFLIGHT_UNVERIFIED",None),1),
        ]
        for name, previous, observations, response, expected, calls in cases:
            with self.subTest(name=name):
                execute = Mock(side_effect=response) if isinstance(response, Exception) else Mock(return_value=response)
                read = Mock()
                with patch("fc_remote_cas.observe_remote_file", side_effect=observations) as observe:
                    result = remote_file_transaction("gattomarcomix/FloppyCert","main","config/file",a,previous,raw,"test",read,execute)
                self.assertEqual(result,expected)
                self.assertEqual(execute.call_count,calls)
                self.assertEqual(observe.call_count,len(observations))
                if calls:
                    self.assertEqual(execute.call_args.args[1]["input"]["expectedHeadOid"],a)


if __name__ == "__main__":
    unittest.main()
