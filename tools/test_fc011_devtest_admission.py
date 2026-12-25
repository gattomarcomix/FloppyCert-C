import json, os, shutil, subprocess, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
BASE = "gattomarcomix/FloppyCert"

class DevAdmissionTests(unittest.TestCase):
    def invoke(self, node, selector, execution=None, change=None, duplicate=False, marker="FLOPPYC"):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("tools/fc011_devtest_admission.sh", "tools/fc011_profiles.py", "config/fc011_node_profiles.json"):
                dest = root / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, dest)
            row = dict(id="test-1", service="DEV_TEST", sha="a"*40, test=selector, state="PENDING", dispatched_at="2026-01-01T00:00:00Z")
            if execution is not None:
                row["execution"] = execution
            row.update(change or {})
            (root / "registry").mkdir()
            (root / "registry/fc011_requests.json").write_text(json.dumps({"requests": [row,row] if duplicate else [row]}))
            env = dict(os.environ, GITHUB_REPOSITORY=node, TEST=selector, SHA="a"*40, RID="test-1", MARKER=marker, GITHUB_OUTPUT=str(root/"output"), GITHUB_ENV=str(root/"env"))
            result = subprocess.run(["bash","tools/fc011_devtest_admission.sh"], cwd=root, env=env, capture_output=True, text=True, timeout=15)
            return result.returncode, {n:(root/n).read_text() if (root/n).exists() else "" for n in ("output","env")}

    def test_common(self):
        for suffix in ("","-A","-B","-C"):
            node = BASE+suffix
            with self.subTest(node=node):
                self.assertEqual(self.invoke(node,"smoke")[0],0)
                for kw in (dict(marker="bad"),dict(duplicate=True),dict(change={"sha":"b"*40}),dict(change={"state":"DONE"}),dict(change={"dispatched_at":None})):
                    self.assertNotEqual(self.invoke(node,"smoke",**kw)[0],0)
                self.assertNotEqual(self.invoke(node,"unknown")[0],0)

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

if __name__ == "__main__":
    unittest.main()
