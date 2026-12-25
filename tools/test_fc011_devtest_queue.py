import unittest
from fc011_devtest_queue import validate_queue

class QueueTests(unittest.TestCase):
    def test_universal_policy(self):
        row = dict(id="r1", sha="a"*40, service="DEV_TEST", test="smoke", state="PENDING", dispatched_at="2026-01-01T00:00:00Z")
        def check(rows):
            return validate_queue({"requests":rows},"r1","a"*40,"smoke")
        self.assertEqual(check([row]),row)
        legacy = dict(row, request_id="r1")
        del legacy["id"]
        self.assertEqual(check([legacy]),legacy)
        for changes in ({"id":None,"request_id":"r1"},{"request_id":"other"},{"dispatched_at":""},{"dispatched_at":" "},{"dispatched_at":False},{"dispatched_at":0},{"dispatched_at":None},{"execution":{"executor":"BYTECODE"}},{"sha":"b"*40},{"state":"DONE"},{"service":"CERT"},{"test":"build"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                check([dict(row,**changes)])
        for rows in ([row,row],[row,legacy],[],[row,None],None):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                check(rows)
