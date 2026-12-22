import unittest
from verify_diagnostic_pair import verify_payloads, CASES, MODES, ORDER

def fixture(identical=True):
    parent = {"columns": sorted(MODES), "cases": []}
    candidate = {"columns": sorted(MODES), "cases": []}
    schedule = {"cases": {}}
    for case in CASES:
        p = {"id": case, "status": "OK", "output": "42", "samples_s": {}}
        c = {"id": case, "status": "OK", "output": "42", "samples_s": {}}
        schedule["cases"][case] = {}
        for mode in MODES:
            p["samples_s"][mode] = [1.0, 1.01, 1.0, 0.99, 1.0]
            c["samples_s"][mode] = [1.0, 1.01, 1.0, 0.99, 1.0]
            batch = {"iterations": 2, "samples_s": [0.6, 0.6], "total_s": 1.2}
            schedule["cases"][case][mode] = {
                "aa": {"status":"PASS","paired_order":ORDER,
                       "left_mad_pct":0.1,"right_mad_pct":0.1,"delta_pct":0.2},
                "paired_batches":{"paired_order":ORDER,"a":[batch]*5,"b":[batch]*5},
            }
        parent["cases"].append(p); candidate["cases"].append(c)
    hashes = {"parent": "a"*64, "candidate": ("a" if identical else "b")*64}
    return parent, candidate, schedule, hashes

class DiagnosticVerifierTest(unittest.TestCase):
    def test_identical_binaries_are_not_product_perf_pass(self):
        p,c,s,h=fixture(True)
        out=verify_payloads(p,c,s,h,"1"*40,"2"*40)
        self.assertEqual(out["matrix_cells"],36)
        self.assertEqual(out["aa_pass_cells"],36)
        self.assertEqual(out["classification"],"DIAGNOSTIC_ONLY_IDENTICAL_BINARIES")
        self.assertEqual(out["product_perf_gate"],"NOT_APPLICABLE_IDENTICAL_BINARIES")

    def test_distinct_binaries_remain_diagnostic_not_official_gate(self):
        p,c,s,h=fixture(False)
        out=verify_payloads(p,c,s,h,"1"*40,"2"*40)
        self.assertEqual(out["classification"],"DIAGNOSTIC_VALIDATED_NOT_OFFICIAL_GATE")
        self.assertEqual(out["product_perf_gate"],"NOT_REQUESTED")

    def test_over_five_percent_is_hard_fail(self):
        p,c,s,h=fixture(False)
        c["cases"][0]["samples_s"]["linear_no_accel"]=[1.06]*5
        with self.assertRaises(RuntimeError):
            verify_payloads(p,c,s,h,"1"*40,"2"*40)

    def test_aa_unreliable_rejected(self):
        p,c,s,h=fixture(False)
        s["cases"][next(iter(CASES))]["linear_accel"]["aa"]["status"]="UNRELIABLE"
        with self.assertRaises(RuntimeError):
            verify_payloads(p,c,s,h,"1"*40,"2"*40)

    def test_output_mismatch_rejected(self):
        p,c,s,h=fixture(False); c["cases"][0]["output"]="different"
        with self.assertRaises(RuntimeError):
            verify_payloads(p,c,s,h,"1"*40,"2"*40)

    def test_missing_workload_rejected(self):
        p,c,s,h=fixture(False); p["cases"].pop()
        with self.assertRaises(ValueError):
            verify_payloads(p,c,s,h,"1"*40,"2"*40)

if __name__ == "__main__":
    unittest.main()
