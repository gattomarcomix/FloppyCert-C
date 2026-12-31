import base64
import hashlib
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fc_comment_queue as q


class Registry(unittest.TestCase):
    def setUp(self):
        self.data = {"archived": {}, "consumed_ids": []}
        raw = json.dumps(self.data).encode()
        self.sha = hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()
        self.item = dict(sha=self.sha, size=len(raw), encoding="base64",
                         content=base64.b64encode(raw).decode())

    def test_inline(self):
        with patch.object(q, "api", return_value=self.item) as api:
            self.assertEqual(q.load_registry("test"), (self.data, self.sha))
            self.assertEqual(api.call_count, 1)

    def test_large(self):
        meta = dict(self.item, encoding="none", content="")
        with patch.object(q, "api", side_effect=[meta, self.item]) as api:
            self.assertEqual(q.load_registry("test"), (self.data, self.sha))
            api.assert_called_with("GET", f"/repos/{q.REPO}/git/blobs/{self.sha}", "test")

    def test_corruption(self):
        for bad in [dict(size=0), dict(sha="0"*40), dict(content="e30=")]:
            with patch.object(q, "api", return_value=dict(self.item, **bad)):
                with self.assertRaises(RuntimeError):
                    q.load_registry("test")

    def test_idle(self):
        with patch.object(q, "api", side_effect=[self.item, []]) as api:
            self.assertEqual(q.process("test"), 0)
            self.assertEqual([x[0][0] for x in api.call_args_list], ["GET", "GET"])

    def batch(self, count, ok):
        self.setUp()
        events = []
        def save(token, data, sha):
            events.append(tuple(data["consumed_ids"]))
            return self.sha
        def delete(token, cid):
            self.assertIn(cid, events[-1])
            return ok
        comments = [dict(id=i, body="BUILD_FAIL") for i in range(count)]
        with patch.object(q, "load_registry", return_value=(self.data, self.sha)), \
             patch.object(q, "list_comments", return_value=comments), \
             patch.object(q, "receipt_for", return_value={"test": True}), \
             patch.object(q, "save_registry", side_effect=save), \
             patch.object(q, "delete_comment", side_effect=delete):
            self.assertEqual(q.process("test"), count if ok else 0)
        return events

    def test_batches(self):
        for n in (1, 40, 41):
            self.assertEqual(len(self.batch(n, True)), (n+39)//40)

    def test_correction(self):
        self.assertEqual(self.batch(1, False), [("0",), ()])


if __name__ == "__main__":
    unittest.main()
