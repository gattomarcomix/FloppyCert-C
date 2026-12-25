"""Offline FC009 gate classification and qualification policy regressions."""
import unittest
import fc009_hierarchical as fc

SHA = "a" * 40

def receipt(status="completed", conclusion="success", sha=SHA):
    return {"display_title": "SAN SHA " + sha, "status": status, "conclusion": conclusion}

class GatePolicyTests(unittest.TestCase):
    def test_receipts(self):
        for runs, expected in (
            ([], "UNKNOWN"), ([receipt()], "PASS"),
            ([receipt(), receipt(conclusion="failure")], "FAIL"),
            ([receipt(), receipt(status="in_progress", conclusion=None)], "UNKNOWN"),
            ([receipt(conclusion="cancelled")], "UNKNOWN"),
            ([receipt(sha="b"*40)], "UNKNOWN"),
        ):
            with self.subTest(expected=expected, runs=runs):
                self.assertEqual(fc.gate_state(runs, "SAN", SHA), expected)

    def test_required(self):
        states = {"R3": "PASS", "SAN": "UNKNOWN", "PERF": "PASS"}
        self.assertFalse(fc.qualification_ready(states))
        self.assertTrue(fc.qualification_ready(states, ("R3", "PERF")))
        states["SAN"] = "FAIL"
        self.assertFalse(fc.qualification_ready(states, ("R3", "PERF")))
        states["SAN"] = "PASS"
        self.assertTrue(fc.qualification_ready(states))

    def test_invalid_policy(self):
        states = {"R3": "PASS", "SAN": "PASS", "PERF": "PASS"}
        for required in ((), ("SAN",), ("R3", "OTHER")):
            with self.assertRaises(ValueError):
                fc.qualification_ready(states, required)
        with self.assertRaises(ValueError):
            fc.qualification_ready({"R3": "PASS"})

if __name__ == "__main__":
    unittest.main()
