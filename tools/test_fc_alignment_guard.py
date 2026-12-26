"""Offline alignment guard regressions."""
import unittest
import fc_alignment_guard as guard


class AlignmentTests(unittest.TestCase):
    def setUp(self):
        self.policy = {"schema_version": 1, "branch": "main",
                       "repositories": list(guard.REPOS),
                       "common": ["tools/shared.py"],
                       "observed_variants": {"tools/variant.py":
                           {r: r for r in guard.REPOS}}}
        self.files = {r: {"tools/shared.py": "same",
                          "tools/variant.py": r,
                          "config/alignment_guard.json": "policy",
                          "tools/fc_alignment_guard.py": "guard"}
                      for r in guard.REPOS}

    def test_match(self):
        self.assertEqual(guard.audit(self.policy, self.files), [])

    def test_missing_common(self):
        del self.files[guard.REPOS[1]]["tools/shared.py"]
        self.assertEqual(guard.audit(self.policy, self.files)[0]["kind"], "COMMON_DRIFT")

    def test_variant_drift(self):
        self.files[guard.REPOS[2]]["tools/variant.py"] = "changed"
        self.assertEqual(guard.audit(self.policy, self.files)[0]["kind"], "VARIANT_DRIFT")

    def test_unclassified(self):
        for files in self.files.values():
            files["tools/new.py"] = "new"
        self.assertEqual(guard.audit(self.policy, self.files)[0]["kind"], "UNCLASSIFIED_SHARED")


class ReconciliationTests(unittest.TestCase):
    def test_authorized_minority_and_missing_target(self):
        approved = "a"*40
        path = "config/shared.json"
        files = {r: {path: "b"*40} for r in guard.REPOS}
        files[guard.REPOS[2]][path] = approved
        del files[guard.REPOS[3]][path]
        self.assertEqual(guard.reconciliation_plan(files, {path: approved}), [
            {"path": path, "expected": approved, "sources": [guard.REPOS[2]],
             "targets": [guard.REPOS[0], guard.REPOS[1], guard.REPOS[3]], "status": "READY"}])
        self.assertEqual(guard.reconciliation_plan(files, {path: "c"*40})[0]["status"],
                         "HOLD_NO_APPROVED_SOURCE")

    def test_idempotent_and_invalid(self):
        path, approved = "config/shared.json", "a"*40
        files = {r: {path: approved} for r in guard.REPOS}
        self.assertEqual(guard.reconciliation_plan(files, {path: approved}), [])
        with self.assertRaises(ValueError):
            guard.reconciliation_plan(files, {path: "main"})
        del files[guard.REPOS[0]]
        with self.assertRaises(ValueError):
            guard.reconciliation_plan(files, {path: approved})


class BlobAcquisitionTests(unittest.TestCase):
    def test_verified_fallback(self):
        import hashlib
        import base64
        raw = b"shared data\n"
        sha = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        valid = dict(sha=sha, encoding="base64", size=len(raw),
                     content=base64.b64encode(raw).decode())
        calls = []
        def fetch(repo, suffix, token):
            calls.append(repo)
            if repo == guard.REPOS[0]:
                raise OSError("offline")
            if repo == guard.REPOS[1]:
                return dict(valid, content=base64.b64encode(b"x"*len(raw)).decode())
            return valid
        self.assertEqual(guard.acquire_approved_blob("config/shared.json", sha, guard.REPOS, "", fetch), raw)
        self.assertEqual(calls, list(guard.REPOS[:3]))
        with self.assertRaises(ValueError):
            guard.acquire_approved_blob("config/shared.json", sha, guard.REPOS[:2], "", fetch)
        with self.assertRaises(ValueError):
            guard.acquire_approved_blob("../shared.json", sha, guard.REPOS, "", fetch)


class AtomicApplicationTests(unittest.TestCase):
    def test_conditional_application(self):
        import hashlib
        from unittest.mock import Mock
        raw = b"approved"
        expected = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        head, previous = "a"*40, "b"*40
        repo, path = guard.REPOS[0], "config/shared.json"
        writer = Mock(return_value=True)
        reader = Mock(side_effect=[(head, previous), ("c"*40, expected)])
        self.assertEqual(guard.apply_verified_blob(repo,path,expected,previous,raw,reader,writer), "ALIGNED")
        writer.assert_called_once_with(repo,path,head,previous,raw)
        for current, status in [(expected,"ALREADY_ALIGNED"),("d"*40,"HOLD_CONCURRENT_CHANGE")]:
            writer.reset_mock()
            self.assertEqual(guard.apply_verified_blob(repo,path,expected,previous,raw,Mock(return_value=(head,current)),writer),status)
            writer.assert_not_called()
        self.assertEqual(guard.apply_verified_blob(repo,path,expected,previous,raw,Mock(return_value=(head,previous)),Mock(return_value=False)), "HOLD_CONCURRENT_CHANGE")
        self.assertEqual(guard.apply_verified_blob(repo,path,expected,previous,raw,Mock(return_value=(head,previous)),Mock(return_value=True)), "HOLD_POSTFLIGHT_DRIFT")
        with self.assertRaises(ValueError):
            guard.apply_verified_blob(repo,path,expected,previous,b"tampered",reader,writer)


class ReconciliationCycleTests(unittest.TestCase):
    def test_single_acquisition_multiple_targets(self):
        import hashlib
        from unittest.mock import Mock, patch
        raw = b"approved"
        expected = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        path = "config/shared.json"
        files = {r: {path: "b"*40} for r in guard.REPOS}
        files[guard.REPOS[2]][path] = expected
        with patch.object(guard, "acquire_approved_blob", return_value=raw) as acquire, patch.object(guard, "apply_verified_blob", return_value="ALIGNED") as apply:
            result = guard.reconcile_approved(files, {path: expected}, "", Mock(), Mock())
            self.assertEqual(acquire.call_count, 1)
            self.assertEqual(apply.call_count, 3)
            self.assertEqual([r["status"] for r in result], ["ALIGNED"]*3)
            self.assertEqual(guard.reconcile_approved(files, {path: "c"*40}, "", Mock(), Mock())[0]["status"], "HOLD_NO_APPROVED_SOURCE")
            self.assertEqual(apply.call_count, 3)



class StreamingFallbackTests(unittest.TestCase):
    def test_fallback_without_central_node(self):
        from unittest.mock import Mock, call
        from fc_blob_acquisition import acquire_verified_bytes
        raw = b"approved"
        expected = guard.git_blob_sha(raw)
        staged = acquire_verified_bytes(iter((raw,)), expected, len(raw))
        fetch = Mock(side_effect=[OSError("offline"), ValueError("corrupt"), staged])
        sources = [guard.REPOS[1], guard.REPOS[1], guard.REPOS[2], guard.REPOS[3]]
        try:
            with guard.acquire_approved_stream("config/shared.json", expected, len(raw), sources, "test-token", fetch) as result:
                self.assertIs(result, staged)
                self.assertEqual(result.read(), raw)
            self.assertTrue(staged.closed)
            self.assertEqual(fetch.call_args_list, [
                call("gattomarcomix/" + repo, expected, len(raw), "test-token")
                for repo in guard.REPOS[1:]])
        finally:
            staged.close()

    def test_all_sources_fail_without_json_fallback(self):
        from unittest.mock import Mock, patch
        fetch = Mock(side_effect=ValueError("invalid blob"))
        with patch.object(guard, "api") as legacy:
            with self.assertRaisesRegex(ValueError, "ALIGNMENT_NO_VERIFIED_BLOB"):
                guard.acquire_approved_stream("config/shared.json", "a"*40, 10, guard.REPOS, "test-token", fetch)
            self.assertEqual(fetch.call_count, 4)
            legacy.assert_not_called()

    def test_invalid_metadata_before_fetch(self):
        from unittest.mock import Mock
        valid = ("config/shared.json", "a"*40, 10, guard.REPOS, "test-token")
        for index, value in [(0, "config/../secret"), (1, "main"), (2, True),
                             (2, -1), (3, []), (3, ["unknown"])]:
            args = list(valid)
            args[index] = value
            fetch = Mock()
            with self.subTest(index=index, value=value):
                with self.assertRaises(ValueError):
                    guard.acquire_approved_stream(*args, fetch=fetch)
                fetch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
