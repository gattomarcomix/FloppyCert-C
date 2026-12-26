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


if __name__ == "__main__":
    unittest.main()
