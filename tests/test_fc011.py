import os
import unittest
from unittest.mock import patch
from tools import fc011_remote_exec as w


class Worker(unittest.TestCase):
    def setUp(self):
        w.root, w.token = "/repos/test", "test"
        self.r = dict(id="x", service="CERT", requester="D", sha="a"*40, state="PENDING",
                      gates=list(w.GATES), dispatched_at="2026-01-01")
        self.rows = [dict(gate=k, status="completed", conclusion="success", run_id=i)
                     for i,k in enumerate(w.GATES,1)]

    @patch.dict(os.environ, FC008_OWNER_TOKEN="owner")
    @patch.object(w,"api")
    def test_exact(self, api):
        w.dispatch(self.r)
        self.assertEqual(api.call_args.args[-1], {"body":"/fc008 poll"})

    @patch.object(w,"publish")
    def test_partial(self, pub):
        with patch.object(w,"evidence",return_value=self.rows[:1]):
            w.reconcile(self.r)
        pub.assert_not_called()
        self.assertEqual(self.r["state"],"RUNNING")

    @patch.object(w,"publish",side_effect=RuntimeError)
    def test_no_false_success(self,pub):
        with patch.object(w,"evidence",return_value=self.rows), self.assertRaises(RuntimeError):
            w.reconcile(self.r)
        self.assertNotEqual(self.r["state"],"PASS")

    @patch.object(w,"publish")
    def test_recover(self,pub):
        self.r["state"]="SUSPENDED"
        with patch.object(w,"remote",return_value=({"requests":[self.r]},"old")), patch.object(w,"write"), patch.object(w,"dispatch") as d, patch.object(w,"evidence",return_value=self.rows):
            w.process()
            d.assert_not_called()
        self.assertEqual(self.r["state"],"PASS")
        pub.assert_called_once()

    def test_duplicate(self):
        with patch.object(w,"remote",return_value=({"requests":[self.r]*2,"dummy":1},"old")), self.assertRaises(RuntimeError):
            w.process()

    @patch.dict(os.environ,GITHUB_SHA="head")
    def test_conflict(self):
        with patch.object(w,"api",side_effect=[{"name":"main","commit":{"sha":"head"}},{"_error":True,"_status":409}]) as a, self.assertRaises(RuntimeError):
            w.write("file",{},"old")
        self.assertEqual(a.call_args.args[-1]["sha"],"old")

    def test_prefix(self):
        with patch.object(w,"api",return_value={"workflow_runs":[{"display_title":"DEV_TEST xy SHA a"}]}):
            self.assertEqual(w.runs(w.DEV,["DEV_TEST x SHA a"],""),[])

    @patch.dict(os.environ,GITHUB_SHA="head")
    def test_receipt_readback_mismatch(self):
        with patch.object(w,"api",side_effect=[{"name":"main","commit":{"sha":"head"}},{"content":{"sha":"blob"}}]), patch.object(w,"remote",side_effect=[(None,None),({"wrong":1},"blob")]), self.assertRaises(RuntimeError):
            w.publish({"request_id":"r"})

    def test_immutable_receipt(self):
        with patch.object(w,"remote",return_value=({"request_id":"r"},"blob")), patch.object(w,"write") as put:
            w.publish({"request_id":"r"})
            with self.assertRaises(RuntimeError):
                w.publish({"request_id":"r","sha":"b"*40})
            put.assert_not_called()

    def test_failed_gate(self):
        self.rows[-1]["conclusion"]="failure"
        with patch.object(w,"publish"), patch.object(w,"evidence",return_value=self.rows):
            w.reconcile(self.r)
        self.assertEqual(self.r["state"],"FAIL")
