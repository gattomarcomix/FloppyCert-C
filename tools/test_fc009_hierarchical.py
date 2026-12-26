"""FC009 fail-closed designation and notification regression tests."""
import base64
import contextlib
import io
import unittest
from unittest.mock import patch

import fc009_hierarchical as fc


SHA = "a" * 40


class FC009Tests(unittest.TestCase):
    def test_empty_designations_are_not_qualified(self):
        self.assertEqual(fc.validate_designations({}), {})

    def test_empty_registry_stops_before_discovery_or_notification(self):
        output = io.StringIO()
        env = {"FLOPPYC_REPO_TOKEN": "source", "GITHUB_TOKEN": "worker"}
        with patch.dict("os.environ", env):
            with patch.object(fc, "load_designations", return_value={}):
                with patch.object(fc, "pages") as pages, patch.object(fc, "api", return_value={"content": base64.b64encode(b'{"schema_version":1,"plans":{}}').decode("ascii")}) as api:
                    with contextlib.redirect_stdout(output):
                        fc.designated_main()
        pages.assert_not_called()
        api.assert_called_once_with("GET", f"/repos/{fc.HUB}/contents/registry/qualified_baselines.json", "worker")
        self.assertIn("FC009_STATUS=NO_QUALIFIED_BASELINE", output.getvalue())
        self.assertNotIn("FC009_STATUS=BINDING_ORDER_ISSUED", output.getvalue())

    def test_designation_requires_explicit_schema(self):
        with self.assertRaisesRegex(RuntimeError, "FC009_INVALID_DESIGNATION_SCHEMA"):
            fc.validate_designations({"plans": {}})

    def test_designation_requires_exact_sha_and_domain_evidence(self):
        valid = {
            "schema": "fc009-designations/v1",
            "plans": {
                "plan/001-a-linear": {
                    "sha": SHA,
                    "domain_gate": {"status": "PASS", "evidence": "A021 run 123"},
                    "lines": ["1", "2", "4"],
                }
            },
        }
        self.assertEqual(fc.validate_designations(valid), valid["plans"])
        invalid_sha = {
            "schema": "fc009-designations/v1",
            "plans": {"plan/001-a-linear": {
                "sha": "not-a-sha",
                "domain_gate": {"status": "PASS", "evidence": "A021 run 123"},
                "lines": ["1", "2", "4"],
            }},
        }
        with self.assertRaisesRegex(RuntimeError, "FC009_INVALID_DESIGNATION_SHA"):
            fc.validate_designations(invalid_sha)
        missing_domain = {
            "schema": "fc009-designations/v1",
            "plans": {"plan/001-a-linear": {"sha": SHA, "lines": ["1"]}},
        }
        with self.assertRaisesRegex(RuntimeError, "FC009_DOMAIN_GATE_NOT_PROVEN"):
            fc.validate_designations(missing_domain)

    def test_line_assignment_must_be_explicit_and_non_overlapping(self):
        missing = {
            "schema": "fc009-designations/v1",
            "plans": {"plan/001-a-linear": {
                "sha": SHA,
                "domain_gate": {"status": "PASS", "evidence": "A021 run 123"},
            }},
        }
        with self.assertRaisesRegex(RuntimeError, "FC009_INVALID_LINE_ASSIGNMENT"):
            fc.validate_designations(missing)
        overlap = {
            "schema": "fc009-designations/v1",
            "plans": {
                "plan/001-a-linear": {
                    "sha": SHA,
                    "domain_gate": {"status": "PASS", "evidence": "A021 run 123"},
                    "lines": ["1", "2"],
                },
                "plan/001-b-jsonb100": {
                    "sha": "b" * 40,
                    "domain_gate": {"status": "PASS", "evidence": "B011 run 456"},
                    "lines": ["2", "4"],
                },
            },
        }
        with self.assertRaisesRegex(RuntimeError, "FC009_AMBIGUOUS_LINE_ASSIGNMENT"):
            fc.validate_designations(overlap)

    def test_exact_gate_requires_completed_pass_for_exact_sha(self):
        good = [{"display_title": "SAN SHA " + SHA,
                 "status": "completed", "conclusion": "success"}]
        self.assertTrue(fc.gate_pass(good, "SAN", SHA))
        self.assertFalse(fc.gate_pass([], "SAN", SHA))
        self.assertFalse(fc.gate_pass(
            [{"display_title": "SAN SHA " + SHA,
              "status": "in_progress", "conclusion": None}], "SAN", SHA))
        self.assertFalse(fc.gate_pass(
            [{"display_title": "SAN SHA " + SHA,
              "status": "completed", "conclusion": "failure"}], "SAN", SHA))
        self.assertFalse(fc.gate_pass(
            [{"display_title": "SAN SHA " + "b" * 40,
              "status": "completed", "conclusion": "success"}], "SAN", SHA))

    def test_no_notifications_never_claims_binding_order(self):
        output = io.StringIO()
        with patch.object(fc, "api") as api, contextlib.redirect_stdout(output):
            self.assertFalse(fc.publish_notifications([], fc.HUB, "token"))
        api.assert_not_called()
        self.assertIn("FC009_STATUS=NO_QUALIFIED_BASELINE", output.getvalue())
        self.assertNotIn("FC009_STATUS=BINDING_ORDER_ISSUED", output.getvalue())

    def test_successful_post_is_explicitly_reported(self):
        output = io.StringIO()
        with patch.object(fc, "api", return_value={"id": 1}) as api, contextlib.redirect_stdout(output):
            self.assertTrue(fc.publish_notifications(["qualified order"], fc.HUB, "token"))
        api.assert_called_once()
        self.assertIn("FC009_ISSUE_COMMENT_POSTED", output.getvalue())
        self.assertIn("FC009_STATUS=BINDING_ORDER_ISSUED", output.getvalue())
        body = api.call_args.args[3]["body"]
        self.assertIn("\n\n---\nFCP v1.19", body)

    def test_failed_post_fails_closed_without_success_status(self):
        output = io.StringIO()
        errors = io.StringIO()
        with patch.object(fc, "api", side_effect=RuntimeError("HTTP 403")):
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                with self.assertRaisesRegex(RuntimeError, "FC009_ISSUE_COMMENT_FAILED"):
                    fc.publish_notifications(["qualified order"], fc.HUB, "token")
        self.assertIn("FC009_ISSUE_COMMENT_FAILED", errors.getvalue())
        self.assertNotIn("FC009_STATUS=BINDING_ORDER_ISSUED", output.getvalue())

    def test_unknown_destination_fails_closed(self):
        with self.assertRaisesRegex(RuntimeError, "FC009_BLOCKED_UNKNOWN_DESTINATION"):
            fc.publish_notifications(["qualified order"], "unknown/repo", "token")



class AuthorityAcquisitionTests(unittest.TestCase):
    def test_pinned_acquisition_and_fail_closed(self):
        from fc_blob_identity import git_blob_sha
        raw = b"hello\n"
        blob = git_blob_sha(raw)
        item = {"type": "file", "sha": blob}
        data = {"sha": blob, "encoding": "base64", "size": len(raw),
                "content": base64.b64encode(raw).decode("ascii")}
        with patch.object(fc, "api", side_effect=[item, data]) as api:
            self.assertEqual(fc.fetch_authority_registry(SHA, blob, "token"), raw)
            self.assertEqual(api.call_args_list[0].args,
                             ("GET", f"/repos/{fc.HUB}/contents/registry/qualified_baselines.json?ref={SHA}", "token"))
            self.assertEqual(api.call_args_list[1].args,
                             ("GET", f"/repos/{fc.HUB}/git/blobs/{blob}", "token"))
        for changes, error in [
            ({"content": "aGVsbG8L"}, "FC009_INVALID_AUTHORITY_BLOB"),
            ({"size": 99}, "FC009_INCOMPLETE_AUTHORITY_BLOB"),
            ({"encoding": "utf8"}, "FC009_INVALID_AUTHORITY_BLOB"),
        ]:
            with self.subTest(changes=changes):
                with patch.object(fc, "api", side_effect=[item, dict(data, **changes)]):
                    with self.assertRaisesRegex(ValueError, error):
                        fc.fetch_authority_registry(SHA, blob, "token")
        with patch.object(fc, "api", return_value={"type": "file", "sha": SHA}) as api:
            with self.assertRaisesRegex(ValueError, "FC009_AUTHORITY_PATH_MISMATCH"):
                fc.fetch_authority_registry(SHA, blob, "token")
            self.assertEqual(api.call_count, 1)
        with patch.object(fc, "api") as api:
            with self.assertRaisesRegex(ValueError, "FC009_INVALID_AUTHORITY_REFERENCE"):
                fc.fetch_authority_registry("main", blob, "token")
            api.assert_not_called()


if __name__ == "__main__":
    unittest.main()
