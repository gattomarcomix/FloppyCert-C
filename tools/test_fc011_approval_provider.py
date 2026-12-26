import unittest
from fc011_approval_provider import build_approval_lookup

class ApprovalProviderTests(unittest.TestCase):
    def test_lookup_and_isolation(self):
        row = {"scope":{"request_id":"r1"}, "decision":"APPROVED"}
        index = {"schema_version":1,"approvals":[row]}
        lookup = build_approval_lookup(index)
        row["decision"] = "DENIED"
        self.assertEqual(lookup("r1")["decision"], "APPROVED")
        lookup("r1")["decision"] = "DENIED"
        self.assertEqual(lookup("r1")["decision"], "APPROVED")
        self.assertIsNone(lookup("unknown"))
        self.assertIsNone(lookup(None))

    def test_invalid_index(self):
        row = {"scope":{"request_id":"r1"}}
        for index in (None, {}, {"schema_version":True,"approvals":[]},
                      {"schema_version":1,"approvals":[row,row]},
                      {"schema_version":1,"approvals":[{"scope":{"request_id":"../r1"}}]}):
            with self.subTest(index=index), self.assertRaises(ValueError):
                build_approval_lookup(index)

    def test_pinned_index(self):
        import hashlib
        from fc011_approval_provider import load_pinned_approval_index
        raw = b'{"schema_version":1,"approvals":[]}'
        digest = hashlib.sha256(raw).hexdigest()
        self.assertIsNone(load_pinned_approval_index(raw, digest)("r1"))
        for bad in (None, "", "0"*64):
            with self.assertRaises(ValueError):
                load_pinned_approval_index(raw, bad)
        with self.assertRaises(ValueError):
            load_pinned_approval_index(raw+b" ", digest)
        duplicate = b'{"schema_version":1,"schema_version":1,"approvals":[]}'
        with self.assertRaises(ValueError):
            load_pinned_approval_index(duplicate, hashlib.sha256(duplicate).hexdigest())
