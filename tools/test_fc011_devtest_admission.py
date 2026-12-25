import json, os, shutil, subprocess, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
BASE = "gattomarcomix/FloppyCert"

class DevAdmissionTests(unittest.TestCase):
    def invoke(self, node, selector, execution=None, change=None, duplicate=False, marker="FLOPPYC", remove=()):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("tools/fc011_devtest_admission.sh", "tools/fc011_devtest_contract.py", "tools/fc011_devtest_queue.py", "tools/fc011_profiles.py", "config/fc011_node_profiles.json"):
                dest = root / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, dest)
            row = dict(id="test-1", service="DEV_TEST", sha="a"*40, test=selector, state="PENDING", dispatched_at="2026-01-01T00:00:00Z")
            if execution is not None:
                row["execution"] = execution
            row.update(change or {})
            for key in remove:
                row.pop(key, None)
            (root / "registry").mkdir()
            (root / "registry/fc011_requests.json").write_text(json.dumps({"requests": [row,row] if duplicate else [row]}))
            env = dict(os.environ, GITHUB_REPOSITORY=node, TEST=selector, SHA="a"*40, RID="test-1", MARKER=marker, GITHUB_OUTPUT=str(root/"output"), GITHUB_ENV=str(root/"env"))
            result = subprocess.run(["bash","tools/fc011_devtest_admission.sh"], cwd=root, env=env, capture_output=True, text=True, timeout=15)
            return result.returncode, {n:(root/n).read_text() if (root/n).exists() else "" for n in ("output","env")}

    def test_common_contract_outputs(self):
        for selector in ("", "smoke", "build"):
            outputs = []
            for suffix in ("", "-A", "-B", "-C"):
                rc, evidence = self.invoke(BASE + suffix, selector)
                self.assertEqual(rc, 0)
                self.assertIn("mode=LINEAR\n", evidence["output"])
                self.assertIn("timeout=60\n", evidence["output"])
                outputs.append(evidence)
            self.assertTrue(all(item == outputs[0] for item in outputs))

    def test_common(self):
        for suffix in ("","-A","-B","-C"):
            node = BASE+suffix
            with self.subTest(node=node):
                self.assertEqual(self.invoke(node,"smoke")[0],0)
                for kw in (dict(marker="bad"),dict(duplicate=True),dict(change={"sha":"b"*40}),dict(change={"state":"DONE"}),dict(change={"dispatched_at":None})):
                    self.assertNotEqual(self.invoke(node,"smoke",**kw)[0],0)
                self.assertNotEqual(self.invoke(node,"unknown")[0],0)

    def test_legacy_queue_semantics(self):
        for suffix in ("","-A","-B","-C"):
            node = BASE+suffix
            cases = [
                (dict(remove=("id",),change={"request_id":"test-1"}), True),
                (dict(change={"id":None,"request_id":"test-1"}), False),
                (dict(change={"id":"other","request_id":"test-1"}), False),
                (dict(change={"dispatched_at":""}), False),
                (dict(change={"dispatched_at":False}), False),
                (dict(change={"dispatched_at":0}), False),
                (dict(remove=("dispatched_at",)), False),
                (dict(change={"service":"CERT"}), False),
                (dict(change={"test":"build"}), False),
                (dict(execution={"executor":"BYTECODE"}), False),
            ]
            for kwargs, expected in cases:
                with self.subTest(node=node,kwargs=kwargs):
                    self.assertEqual(self.invoke(node,"smoke",**kwargs)[0] == 0, expected)

    def test_specialized(self):
        cases = [
            ("-A","1770_vm_cfg_proof_reuse",dict(executor="LINEAR",accel=["0","1"],timeout_seconds=60,tests=["1770_vm_cfg_proof_reuse"]),"output","test_id=1770"),
            ("-B","winapi_smoke",dict(executor="HOST_NATIVE",timeout_seconds=60,tests=["winapi_smoke"]),"output",""),
            ("-C","D024_DIAGNOSTIC_RUNNER",dict(expected_unittest_count=3),"env","EXPECTED_D024_COUNT=3")]
        for suffix,selector,execution,output,expected in cases:
            with self.subTest(selector=selector):
                rc,evidence=self.invoke(BASE+suffix,selector,execution)
                self.assertEqual(rc,0)
                self.assertIn(expected,evidence[output])
                self.assertNotEqual(self.invoke(BASE+suffix,selector,{})[0],0)
                self.assertNotEqual(self.invoke(BASE,selector,execution)[0],0)

    def test_all_catalog_selectors(self):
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
        for node, profile in data["profiles"].items():
            for selector in data["selector_catalog"]:
                with self.subTest(node=node,selector=selector):
                    rc,_ = self.invoke(node,selector,contracts.get(selector))
                    self.assertEqual(rc == 0,selector in profile["dev_test_selectors"])
                    if selector in contracts and selector in profile["dev_test_selectors"]:
                        self.assertNotEqual(self.invoke(node,selector,{})[0],0)

if __name__ == "__main__":
    unittest.main()
