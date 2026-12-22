import unittest

from perf_batch_control import (
    calibrate_iterations,
    classify_aa,
    run_aa_control,
    run_paired_batches,
)


def runner(value):
    return lambda: (0, "ok", value)


class BatchControlTest(unittest.TestCase):
    def test_calibration_uses_one_count_for_both_sides(self):
        plan = calibrate_iterations(runner(0.20), runner(0.25), "ok")
        self.assertEqual(plan["iterations"], 5)
        self.assertGreaterEqual(plan["estimated_a_s"], 1.0)
        self.assertGreaterEqual(plan["estimated_b_s"], 1.0)

    def test_calibration_fails_closed_at_iteration_cap(self):
        with self.assertRaises(RuntimeError):
            calibrate_iterations(runner(0.00001), runner(0.00002), "ok",
                                 max_iterations=10)

    def test_aa_same_binary_passes_and_retains_all_samples(self):
        result = run_aa_control(runner(0.25), 4, "ok")
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(len(result["a"]), 5)
        self.assertEqual(len(result["b"]), 5)
        self.assertEqual(result["paired_order"],
                         ["A_THEN_B", "B_THEN_A", "A_THEN_B",
                          "B_THEN_A", "A_THEN_B"])
        self.assertEqual(len(result["a"][0]["samples_s"]), 4)
        self.assertGreaterEqual(result["a"][0]["total_s"], 1.0)

    def test_aa_drift_is_unreliable_not_pass(self):
        result = run_paired_batches(runner(0.25), runner(0.30), 4, "ok")
        verdict = classify_aa(result["a"], result["b"], result["paired_order"])
        self.assertEqual(verdict["status"], "UNRELIABLE")
        self.assertGreater(verdict["delta_pct"], 5.0)

    def test_bad_output_fails_closed(self):
        with self.assertRaises(RuntimeError):
            run_aa_control(lambda: (0, "wrong", 0.25), 4, "ok")

    def test_nonzero_exit_fails_closed(self):
        with self.assertRaises(RuntimeError):
            run_aa_control(lambda: (2, "ok", 0.25), 4, "ok")

    def test_short_batch_fails_closed(self):
        with self.assertRaises(RuntimeError):
            run_aa_control(runner(0.10), 4, "ok")

    def test_unbalanced_order_rejected(self):
        result = run_paired_batches(runner(0.25), runner(0.25), 4, "ok")
        order = list(result["paired_order"])
        order[1] = "A_THEN_B"
        with self.assertRaises(ValueError):
            classify_aa(result["a"], result["b"], order)


if __name__ == "__main__":
    unittest.main()
