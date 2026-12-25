"""Compare staged resolver against live admission for all authorized selectors."""
import json
import tempfile
import unittest
from pathlib import Path
from fc011_devtest_contract import resolve_contract
from test_fc011_devtest_admission import DevAdmissionTests, ROOT

class ContractParityTests(unittest.TestCase):
    def test_parity(self):
        data = json.loads((ROOT / "config/fc011_node_profiles.json").read_text())
        contracts = {}
        for selector in ("2358_vm_mono_wide_fibonacci","2387_expr_relational","2601_vm_recursive_profile"):
            contracts[selector] = dict(executor="BYTECODE",accel=["0","1"],sanitizers=["ASan","UBSan"],timeout_seconds=60,tests=[selector])
        contracts["2601_vm_recursive_profile"]["profile_make_variable"] = "BABYC_PERF106_R18_PROFILE=1 BABYC_PERF106_R23_PROFILE=1"
        for selector in ("1770_vm_cfg_proof_reuse","2522_ini_get_bytecopy_source"):
            contracts[selector] = dict(executor="LINEAR",accel=["0","1"],timeout_seconds=60,tests=[selector])
        for selector in ("abi_ffi_b009_repeat_gate","fc013_aggregate_cells"):
            contracts[selector] = dict(expected_test_count=3)
        contracts["app110_linear_member_extent"] = dict(expected_test_count=3,command="python3 -m unittest -v verification/abi_ffi_b005/test_app110_linear_member_extent.py",timeout_seconds=60,tests=["app110_linear_member_extent"])
        contracts["winapi_smoke"] = dict(executor="HOST_NATIVE",timeout_seconds=60,tests=["winapi_smoke"])
        contracts["D024_DIAGNOSTIC_RUNNER"] = dict(expected_unittest_count=3)
        live = DevAdmissionTests()
        for node, profile in data["profiles"].items():
            for selector in profile["dev_test_selectors"]:
                for execution in (contracts.get(selector), {}):
                    with self.subTest(node=node,selector=selector,execution=execution), tempfile.TemporaryDirectory() as tmp:
                        rc, evidence = live.invoke(node,selector,execution)
                        output, env = Path(tmp)/"output", Path(tmp)/"env"
                        try:
                            resolve_contract(selector, {"execution":execution}, output, env)
                            accepted = True
                        except SystemExit:
                            accepted = False
                        self.assertEqual(accepted, rc == 0)
                        if accepted:
                            for name,path in (("output",output),("env",env)):
                                if evidence[name]:
                                    self.assertEqual(path.read_text(),evidence[name])

    def test_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(SystemExit):
                resolve_contract("unknown",{},Path(tmp)/"output")

if __name__ == "__main__":
    unittest.main()
