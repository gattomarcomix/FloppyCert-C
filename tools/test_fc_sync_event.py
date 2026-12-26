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

if __name__ == "__main__":
    unittest.main()
