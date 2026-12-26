import unittest
from fc_sync_event import authoritative_change

class SyncEventTests(unittest.TestCase):
    def test_matrix(self):
        for authority in ("gattomarcomix/FloppyCert","gattomarcomix/FloppyCert-A"):
            def check(repo=authority, branch="refs/heads/main", before="a"*40, after="b"*40, paths=("config/index.json",)):
                return authoritative_change(repo,branch,before,after,paths,authority=authority,authoritative_path="config/index.json")
            self.assertTrue(check())
            self.assertFalse(check(repo="gattomarcomix/FloppyCert-C"))
            self.assertFalse(check(branch="refs/heads/other"))
            self.assertFalse(check(paths=["config/other.json"]))
            self.assertFalse(check(after="a"*40))
            for invalid in ("0"*40,"main",None):
                with self.assertRaisesRegex(ValueError,"FCE_INVALID_SYNC_EVENT"):
                    check(before=invalid)
                with self.assertRaisesRegex(ValueError,"FCE_INVALID_SYNC_EVENT"):
                    check(after=invalid)
            for invalid in (None,"config/index.json",[1]):
                with self.assertRaisesRegex(ValueError,"FCE_INVALID_SYNC_PATHS"):
                    check(paths=invalid)

    def test_invalid_policy(self):
        for authority,path in (("", "config/index.json"),("repo",""),(None,"path")):
            with self.assertRaisesRegex(ValueError,"FCE_INVALID_SYNC_POLICY"):
                authoritative_change("repo","refs/heads/main","a"*40,"b"*40,[],authority=authority,authoritative_path=path)


class SynchronizationTests(unittest.TestCase):
    def test_identity(self):
        from fc_sync_event import synchronization_identity as identity
        import hashlib
        a = "a"*40
        expected = hashlib.sha256(('["FCE_SYNC_V1","repo","config/index.json",42,"'+a+'"]').encode("ascii")).hexdigest()
        self.assertEqual(identity("repo","config/index.json",42,a),expected)
        for args in (("other","config/index.json",42,a),("repo","config/other.json",42,a),("repo","config/index.json",43,a),("repo","config/index.json",42,"b"*40)):
            self.assertNotEqual(identity(*args),expected)
        for args in (("", "path",42,a),("repo","../path",42,a),("repo","path",True,a),("repo","path",42,"0"*40),("repo","path",42,"main")):
            with self.assertRaises(ValueError):
                identity(*args)

    def test_reconciliation_matrix(self):
        from fc_sync_event import classify_synchronization as classify
        a,b = "a"*40,"b"*40
        for current,incoming,floor,expected in (
            (None,(42,a),42,"ADVANCE"),
            (None,(41,a),42,"ROLLBACK"),
            ((42,a),(42,a),42,"UNCHANGED"),
            ((42,a),(42,b),42,"CONFLICT"),
            ((42,a),(41,b),40,"ROLLBACK"),
            ((42,a),(45,b),42,"ADVANCE"),
            ((42,a),(42,a),43,"ROLLBACK"),
            ((42,a),(43,b),44,"ROLLBACK"),
        ):
            with self.subTest(current=current,incoming=incoming,floor=floor):
                self.assertEqual(classify("repo","config/index.json",current,incoming,floor)[0],expected)
        with self.assertRaises(ValueError):
            classify("repo","config/index.json",None,(42,a),None)

    def test_missed_and_duplicate_delivery(self):
        from fc_sync_event import classify_synchronization as classify
        a,b,c = "a"*40,"b"*40,"c"*40
        current = (40,a)
        # A missed intermediate notification is recovered by observing latest state.
        incoming = (43,c)
        status, periodic_id = classify("repo","config/index.json",current,incoming,40)
        self.assertEqual(status,"ADVANCE")
        current = incoming
        status, delayed_id = classify("repo","config/index.json",current,incoming,43)
        self.assertEqual((status,delayed_id),("UNCHANGED",periodic_id))
        self.assertEqual(classify("repo","config/index.json",current,(41,b),43)[0],"ROLLBACK")


if __name__ == "__main__":
    unittest.main()
