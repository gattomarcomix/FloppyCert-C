import unittest
from fc_cert_admission import certification_keys, reserved_keys

class AdmissionTests(unittest.TestCase):
    def request(self, **kw):
        r = dict(service="CERT", sha="a"*40, gates=["R3","SAN","PERF"],
                 state="RUNNING", dispatched_at="2026-12-25T00:00:00Z")
        r.update(kw)
        return r

    def test_exact_keys(self):
        self.assertEqual(certification_keys(self.request()),
                         {("a"*40,g) for g in ("R3","SAN","PERF")})

    def test_invalid_sha(self):
        with self.assertRaises(ValueError):
            certification_keys(self.request(sha="a"*8))

    def test_missing_gate(self):
        with self.assertRaises(ValueError):
            certification_keys(self.request(gates=["R3","SAN"]))

    def test_duplicate_gate(self):
        with self.assertRaises(ValueError):
            certification_keys(self.request(gates=["R3","SAN","SAN"]))

    def test_reservation(self):
        self.assertEqual(reserved_keys([self.request()]), certification_keys(self.request()))

    def test_duplicate_reservation(self):
        with self.assertRaises(ValueError):
            reserved_keys([self.request(), self.request()])

    def test_terminal_ignored(self):
        self.assertFalse(reserved_keys([self.request(state="PASS"),self.request(state="FAIL")]))

    def test_undispatched_ignored(self):
        self.assertFalse(reserved_keys([self.request(state="PENDING",dispatched_at=None)]))

    def test_devtest_ignored(self):
        self.assertFalse(reserved_keys([self.request(service="DEV_TEST")]))
