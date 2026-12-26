import unittest
from fc_registry import HUB
from fc_federated_identity import FLEET, resolve_worker, is_federated_worker


class IdentityTests(unittest.TestCase):
    def test_canonical_membership(self):
        self.assertEqual(FLEET, (HUB, HUB+"-A", HUB+"-B", HUB+"-C"))
        for worker in FLEET:
            self.assertTrue(is_federated_worker(worker))
            self.assertEqual(resolve_worker(worker), worker)
            self.assertEqual(resolve_worker(worker, worker), worker)

    def test_cross_worker_impersonation(self):
        for checkout in FLEET:
            for requested in FLEET:
                if checkout != requested:
                    self.assertIsNone(resolve_worker(checkout, requested))

    def test_invalid_checkout(self):
        for invalid in (None, "", False, 1, [], {}, HUB+"-D",
                        HUB.lower(), HUB+" ", "other/FloppyCert"):
            self.assertFalse(is_federated_worker(invalid))
            self.assertIsNone(resolve_worker(invalid))
            for worker in FLEET:
                self.assertIsNone(resolve_worker(invalid, worker))

    def test_invalid_requested_worker(self):
        for worker in FLEET:
            for invalid in ("", False, 1, [], {}, HUB+"-D", HUB+" "):
                self.assertIsNone(resolve_worker(worker, invalid))


if __name__ == "__main__":
    unittest.main()
