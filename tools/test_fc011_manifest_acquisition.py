"""Offline tests: no private data or network access."""
import base64
import hashlib
import unittest
from unittest.mock import Mock
from fc011_manifest_acquisition import acquire_manifest

class ManifestAcquisitionTests(unittest.TestCase):
    def test_exact_revision_and_blob(self):
        path = "inbox/LINE-0/example.json"
        rev = "a"*40
        raw = b'{"requests":[]}'
        item = dict(type="file", path=path, encoding="base64",
                    content=base64.b64encode(raw).decode(),
                    sha=hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest())
        api = Mock(return_value=item)
        self.assertEqual(acquire_manifest(api, "offline", path, rev, rev), {"requests":[]})
        api.assert_called_once_with("GET", "/repos/gattomarcomix/FloppyChat/contents/"+path+"?ref="+rev, "offline")
        for bad in (dict(item, sha="b"*40), dict(item, path="other"), {"_error":True}):
            with self.assertRaises(ValueError):
                acquire_manifest(Mock(return_value=bad), "offline", path, rev, rev)

    def test_reject_before_network(self):
        api = Mock()
        rev = "a"*40
        for path, revision, approved, token in (
            ("inbox/LINE-0/a.json", rev, "b"*40, "offline"),
            ("inbox/LINE-0/a.json", "main", "main", "offline"),
            ("inbox/LINE-0/../a.json", rev, rev, "offline"),
            ("inbox/LINE-0/a.json", rev, rev, "")):
            with self.assertRaises(ValueError):
                acquire_manifest(api, token, path, revision, approved)
        api.assert_not_called()
