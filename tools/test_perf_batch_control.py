import unittest
from perf_batch_control import batch, classify_aa

class BatchTest(unittest.TestCase):
    def test_equal(self):
        row = batch(lambda: (0, "ok", .25), 4, "ok")
        self.assertEqual(classify_aa([row]*5, [row]*5)["status"], "PASS")
    def test_noise(self):
        a = batch(lambda: (0, "ok", .25), 4, "ok")
        b = batch(lambda: (0, "ok", .30), 4, "ok")
        self.assertEqual(classify_aa([a]*5, [b]*5)["status"], "UNRELIABLE")
    def test_short(self):
        with self.assertRaises(RuntimeError):
            batch(lambda: (0, "ok", .1), 4, "ok")
    def test_output(self):
        with self.assertRaises(RuntimeError):
            batch(lambda: (0, "bad", .25), 4, "ok")
    def test_unequal(self):
        a = batch(lambda: (0, "ok", .25), 4, "ok")
        b = batch(lambda: (0, "ok", .25), 5, "ok")
        with self.assertRaises(ValueError):
            classify_aa([a]*5, [b]*5)

if __name__ == "__main__":
    unittest.main()
