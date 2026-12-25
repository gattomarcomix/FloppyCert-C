#!/usr/bin/env python3
"""FC011 unit checks. No network."""
import pathlib
import re
import unittest
from unittest.mock import patch
import fc011_remote_exec as worker

SRC = pathlib.Path(__file__).with_name("fc011_remote_exec.py").read_text(encoding="utf-8")
WORKFLOW = pathlib.Path(__file__).parents[1] / ".github" / "workflows" / "fc011-devtest.yml"
WORKFLOW_SRC = WORKFLOW.read_text(encoding="utf-8")

def expanded_workflow(source):
    def expand(match):
        path = pathlib.Path(__file__).with_name(match.group(1))
        source = path.read_text()
        if path.name == "fc011_devtest_admission.sh" and "from fc011_devtest_contract import resolve_contract" in source:
            source += "\n" + path.with_name("fc011_devtest_contract.py").read_text()
        return "\n".join("          " + line for line in source.splitlines())
    return re.sub(r"(?m)^          bash (?:\.\./)?tools/(fc011_devtest_[a-z0-9_]+\.sh)(?: [a-z0-9]+)?$", expand, source)

WORKFLOW_SRC = expanded_workflow(WORKFLOW_SRC)


class FC011Test(unittest.TestCase):
    def test_authorized_dev_test_allowed(self):
        self.assertTrue({"", "smoke", "build"} <= worker.DEV_TEST_SELECTORS)
        self.assertIn("unsupported_test", SRC)

    def test_missing_sha_is_a_hold(self):
        self.assertIn('missing_or_invalid_sha', SRC)
        self.assertRegex(SRC, r'not re\.fullmatch\("\[0-9a-f\]\{40\}"')

    def test_cert_requires_three_gates(self):
        self.assertIn("missing_gates_or_ambiguous_cert", SRC)
        self.assertIn('"R3"', SRC)
        self.assertIn('"SAN"', SRC)
        self.assertIn('"PERF"', SRC)

    def test_cert_dispatch_uses_owner_approved_workflow_token(self):
        request = dict(service="CERT", sha="a"*40, parent_sha="b"*40,
                       gates=["R3", "SAN", "PERF"])
        with patch.dict("os.environ", {"FC008_OWNER_APPROVED": "true"}), \
                patch.object(worker, "root", "/repos/test", create=True), \
                patch.object(worker, "token", "mock", create=True), \
                patch.object(worker, "api", return_value={"_status": 204}) as api:
            result = worker.dispatch(request)
        self.assertEqual(result["_status"], 204)
        self.assertEqual(api.call_count, 3)
        for call, gate in zip(api.call_args_list, request["gates"]):
            method, path, token, body = call.args
            self.assertEqual(method, "POST")
            self.assertTrue(path.endswith(worker.GATES[gate] + "/dispatches"))
            self.assertEqual(token, "mock")
            self.assertEqual(body["inputs"]["source_sha"], request["sha"])
            if gate == "PERF":
                self.assertEqual(body["inputs"]["parent_sha"], request["parent_sha"])

    def test_cert_dispatch_requires_explicit_owner_poll(self):
        with patch.dict("os.environ", {"FC008_OWNER_APPROVED": "false"}), \
                patch.object(worker, "api") as api:
            with self.assertRaises(RuntimeError):
                worker.dispatch({"service": "CERT"})
            api.assert_not_called()

    def test_historical_dev_test_workflow_revision_is_pinned(self):
        evidence = SRC.split("def evidence", 1)[1].split("def reconcile", 1)[0]
        self.assertIn('r["worker_workflow_sha"] = worker_workflow_sha', evidence)
        self.assertIn('worker_workflow_sha=worker_workflow_sha', evidence)
        self.assertIn("FC011_WORKFLOW_REVISION_MISMATCH", evidence)
        self.assertIn("unverified DEV_TEST revision", evidence)
        request = dict(service="DEV_TEST", sha="a"*40, id="test",
                       dispatched_at="2026-01-01T00:00:00Z", worker_workflow_sha="old")
        with patch.object(worker, "runs", return_value=[{"head_sha": "b"*40}]), \
                patch.object(worker, "root", "/repos/test", create=True), \
                patch.object(worker, "token", "mock", create=True), \
                patch.object(worker, "api", return_value={"sha": "different"}):
            with self.assertRaisesRegex(RuntimeError, "FC011_WORKFLOW_REVISION_MISMATCH"):
                worker.evidence(request)

    @unittest.skipUnless("winapi_smoke" in worker.DEV_TEST_SELECTORS, "WINAPI selector contract")
    def test_winapi_uses_canonical_cmake_and_fault_injection_targets(self):
        self.assertIn("-DWINAPI_THREADS=ON", WORKFLOW_SRC)
        self.assertIn("-DWINAPI_SHMEM=ON", WORKFLOW_SRC)
        self.assertIn("-DBUILD_TESTING=ON", WORKFLOW_SRC)
        self.assertIn("--target winapi", WORKFLOW_SRC)
        self.assertIn("cmake --build", WORKFLOW_SRC)
        self.assertIn("ctest --test-dir", WORKFLOW_SRC)
        self.assertIn('"fault_injection": True', WORKFLOW_SRC)
        self.assertNotIn("find . -type f -name '*.o'", WORKFLOW_SRC)
        self.assertNotIn("winapi/tests/smoke.c", WORKFLOW_SRC)

    @unittest.skipUnless("winapi_smoke" in worker.DEV_TEST_SELECTORS, "WINAPI selector contract")
    def test_winapi_build_link_runtime_outcomes_are_separate(self):
        for step in ("winapi_configure", "winapi_build", "winapi_link", "winapi_runtime"):
            self.assertIn("id: " + step, WORKFLOW_SRC)
        self.assertIn('"build_status": stages["build"]', WORKFLOW_SRC)
        self.assertIn('"link_status": stages["link"]', WORKFLOW_SRC)
        self.assertIn('"runtime_status": stages["runtime"]', WORKFLOW_SRC)
        self.assertIn("winapi-result.json", WORKFLOW_SRC)

    def test_no_silent_dispatch_without_sha(self):
        process = SRC.split("def process", 1)[1]
        self.assertLess(process.find("missing_or_invalid_sha"), process.find("dispatch(r)"))


    @unittest.skipUnless("2601_vm_recursive_profile" in worker.DEV_TEST_SELECTORS, "A selector contract")
    def test_targeted_dev_test_selectors_are_explicitly_allowlisted(self):
        for selector in ("1770_vm_cfg_proof_reuse",
                         "2358_vm_mono_wide_fibonacci",
                         "2387_expr_relational", "2522_ini_get_bytecopy_source"):
            self.assertIn(selector, worker.DEV_TEST_SELECTORS)
        self.assertIn("DEV_TEST_SELECTORS", SRC)
        self.assertIn("unsupported_test", SRC)

    @unittest.skipUnless("2601_vm_recursive_profile" in worker.DEV_TEST_SELECTORS, "A selector contract")
    def test_2601_profile_selector_is_explicitly_allowlisted(self):
        self.assertIn("2601_vm_recursive_profile", worker.DEV_TEST_SELECTORS)

    @unittest.skipUnless("2601_vm_recursive_profile" in worker.DEV_TEST_SELECTORS, "A selector contract")
    def test_2601_profile_contract_is_separate_from_original_san_tests(self):
        workflow = (pathlib.Path(__file__).parents[1] / ".github" / "workflows" / "fc011-devtest.yml").read_text(encoding="utf-8")
        workflow = expanded_workflow(workflow)
        self.assertIn("BABYC_PERF106_R18_PROFILE=1", workflow)
        self.assertIn("invalid_2601_profile_execution_contract", workflow)
        self.assertIn("ASan", workflow)
        self.assertIn("UBSan", workflow)
        self.assertIn("profile-result.json", workflow)
        self.assertIn("stdout_oracle_match", workflow)
        self.assertIn("profile-{accel}.stderr.raw", workflow)
        numbered = workflow.split("      - name: Execute authorized numbered regression", 1)[1].split("\n      - ", 1)[0]
        condition = next(line.strip() for line in numbered.splitlines() if line.strip().startswith("if:"))
        if "inputs.test != '2601_vm_recursive_profile'" not in condition:
            self.assertCountEqual(re.findall(r"inputs.test == '([^']*)'", condition), [
                "1770_vm_cfg_proof_reuse", "2358_vm_mono_wide_fibonacci",
                "2387_expr_relational", "2522_ini_get_bytecopy_source"])
            self.assertNotIn("2601_vm_recursive_profile", condition)

    def test_dispatch_rejection_body_is_persisted_for_diagnosis(self):
        self.assertIn('last_error_body=(response.get("_body", "") or "")[:1000]', SRC)

    @unittest.skipUnless("F0_REACHABLE_RECIPE_CENSUS" in worker.DEV_TEST_SELECTORS, "C selector contract")
    def test_f0_artifact_step_is_outside_shell_conditional(self):
        self.assertRegex(WORKFLOW_SRC, r"(?m)^          fi\n      - name: ")
        self.assertRegex(WORKFLOW_SRC, r"(?m)^      - name: Publish F0 census evidence$")
        block = WORKFLOW_SRC.split("      - name: Publish F0 census evidence", 1)[1].split("\n      - name:", 1)[0]
        self.assertIn("uses: actions/upload-artifact@v4", block)
        self.assertIn("path: ${{ runner.temp }}/census.json", block)
        self.assertIn('if: always() && inputs.test == \'F0_REACHABLE_RECIPE_CENSUS\'', WORKFLOW_SRC)
        self.assertIn('path: ${{ runner.temp }}/census.json', WORKFLOW_SRC)
        self.assertNotIn('retention-days: 7\n          fi', WORKFLOW_SRC)

    @unittest.skipUnless("F0_REACHABLE_RECIPE_CENSUS" in worker.DEV_TEST_SELECTORS, "C selector contract")
    def test_2192_scope_selector_is_explicitly_authorized(self):
        self.assertIn("2192_ffi_callback_int_native", worker.DEV_TEST_SELECTORS)
        self.assertIn('2192_ffi_callback_int_native', WORKFLOW_SRC)
        self.assertIn('LINEAR BYTECODE', WORKFLOW_SRC)
        self.assertIn('BABYC_FALLBACK=0', WORKFLOW_SRC)
        self.assertIn('BABYC_NO_MEMO=0', WORKFLOW_SRC)
        self.assertIn('2192-result.json', WORKFLOW_SRC)

    @unittest.skipUnless("F0_REACHABLE_RECIPE_CENSUS" in worker.DEV_TEST_SELECTORS, "C selector contract")
    def test_2192_matrix_continues_after_an_axis_failure(self):
        block = WORKFLOW_SRC.split("Execute 2192 four-axis scope regression", 1)[1].split("Execute requested test", 1)[0]
        self.assertIn("overall_rc=0", block)
        self.assertIn('if [ "$rc" -ne 0 ]; then overall_rc=1; fi', block)
        self.assertNotIn('if [ "$rc" -ne 0 ]; then exit "$rc"; fi', block)
        self.assertIn('"overall_status":"PASS" if passed else "FAIL"', block)

if __name__ == "__main__":
    unittest.main()
