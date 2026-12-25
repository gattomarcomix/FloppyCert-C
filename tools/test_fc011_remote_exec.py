#!/usr/bin/env python3
"""FC011 unit checks. No network."""
import pathlib
import re
import unittest

SRC = pathlib.Path(__file__).with_name("fc011_remote_exec.py").read_text(encoding="utf-8")
WORKFLOW = pathlib.Path(__file__).parents[1] / ".github" / "workflows" / "fc011-devtest.yml"
WORKFLOW_SRC = WORKFLOW.read_text(encoding="utf-8")


class FC011Test(unittest.TestCase):
    def test_authorized_dev_test_allowed(self):
        self.assertIn('"F0_REACHABLE_RECIPE_CENSUS"', SRC)
        self.assertIn("unsupported_test", SRC)

    def test_missing_sha_is_a_hold(self):
        self.assertIn('missing_or_invalid_sha', SRC)
        self.assertRegex(SRC, r'not re\.fullmatch\("\[0-9a-f\]\{40\}"')

    def test_cert_requires_three_gates(self):
        self.assertIn("missing_gates_or_ambiguous_cert", SRC)
        self.assertIn('"R3"', SRC)
        self.assertIn('"SAN"', SRC)
        self.assertIn('"PERF"', SRC)

    def test_historical_dev_test_workflow_revision_is_pinned(self):
        evidence = SRC.split("def evidence", 1)[1].split("def reconcile", 1)[0]
        self.assertIn('r["worker_workflow_sha"] = worker_workflow_sha', evidence)
        self.assertIn('worker_workflow_sha=worker_workflow_sha', evidence)
        self.assertIn("FC011_WORKFLOW_REVISION_MISMATCH", evidence)
        self.assertNotIn("unverified DEV_TEST revision", evidence)

    def test_dispatch_rejection_body_is_persisted_for_diagnosis(self):
        self.assertIn('last_error_body=(response.get("_body", "") or "")[:1000]', SRC)

    def test_f0_artifact_step_is_outside_shell_conditional(self):
        close = '            grep -Fxq FC011_OK "$RUNNER_TEMP/smoke"\n          fi\n      - name: Publish F0 census evidence'
        self.assertIn(close, WORKFLOW_SRC)
        self.assertIn('if: always() && inputs.test == \'F0_REACHABLE_RECIPE_CENSUS\'', WORKFLOW_SRC)
        self.assertIn('path: ${{ runner.temp }}/census.json', WORKFLOW_SRC)
        self.assertNotIn('retention-days: 7\n          fi', WORKFLOW_SRC)

    def test_no_silent_dispatch_without_sha(self):
        process = SRC.split("def process", 1)[1]
        self.assertLess(process.find("missing_or_invalid_sha"), process.find("dispatch(r)"))

    def test_2192_scope_selector_is_explicitly_authorized(self):
        self.assertIn('"2192_ffi_callback_int_native"', SRC)
        self.assertIn('2192_ffi_callback_int_native', WORKFLOW_SRC)
        self.assertIn('LINEAR BYTECODE', WORKFLOW_SRC)
        self.assertIn('BABYC_FALLBACK=0', WORKFLOW_SRC)
        self.assertIn('BABYC_NO_MEMO=0', WORKFLOW_SRC)
        self.assertIn('2192-result.json', WORKFLOW_SRC)

    def test_2192_matrix_continues_after_an_axis_failure(self):
        block = WORKFLOW_SRC.split("Execute 2192 four-axis scope regression", 1)[1].split("Execute requested test", 1)[0]
        self.assertIn("overall_rc=0", block)
        self.assertIn('if [ "$rc" -ne 0 ]; then overall_rc=1; fi', block)
        self.assertNotIn('if [ "$rc" -ne 0 ]; then exit "$rc"; fi', block)
        self.assertIn('"overall_status":"PASS" if passed else "FAIL"', block)


if __name__ == "__main__":
    unittest.main()
