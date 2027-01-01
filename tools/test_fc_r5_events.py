"""Offline R5 event and API regression tests."""
import copy
import os
import tempfile
import unittest
import urllib.error
from unittest.mock import patch
import fc_r5_events as events
import fc_applicability as app
import fc009_hierarchical as fc

A, B = 'a'*40, 'b'*40
NAME = 'line/1-example'


class Memory:
    def __init__(self):
        self.data = dict(tips={}, pending={}, checks={}, resolved={}, dirty=True, at=0)
        self.now, self.sha = 100, None

    def load(self):
        return copy.deepcopy(self.data), self.now

    def save(self, data):
        self.sha = 'written'
        self.data = copy.deepcopy(data)
        return self.now


class Events(unittest.TestCase):
    def setUp(self):
        self.store = Memory()
        self.calls = []
        self.tip = A

    def discover(self):
        self.calls.append(1)
        return events.rows({NAME:self.tip})

    def run_tick(self, trigger=False, leader=True, scan=None):
        return events.acquire_events(self.store, trigger, leader, scan or self.discover, lambda:{A[:7]:A})

    def test_idle_trigger_takeover(self):
        self.run_tick(True, False)
        for i in range(24):
            self.run_tick(False, i % 4 == 0)
        self.assertEqual(len(self.calls), 1)
        self.tip = B
        self.run_tick(True, False)
        self.run_tick(True)
        self.assertEqual(self.run_tick()['pending'], {A:NAME, B:NAME})

    def test_missed_wake(self):
        self.run_tick()
        self.store.now += events.RECOVERY
        self.tip = B
        self.run_tick(False, False)
        self.assertEqual(self.run_tick()['tips'][NAME], B)
        self.assertEqual(len(self.calls), 2)

    def test_outage_and_partial_page(self):
        self.run_tick()
        def bad():
            yield events.rows({NAME:B})[0]
            raise OSError()
        self.assertTrue(self.run_tick(True, scan=bad)['dirty'])
        self.assertEqual(self.store.data['tips'], {NAME:A})
        self.tip = B
        self.assertEqual(self.run_tick()['pending'], {A:NAME, B:NAME})

    def test_conflict(self):
        save = self.store.save
        def conflict(value):
            if not self.store.sha:
                save(dict(value, pending={B:NAME}))
                raise urllib.error.HTTPError('',409,'',{},None)
            return save(value)
        with patch.object(self.store, 'save', side_effect=conflict):
            self.run_tick(True)
        self.assertEqual(self.store.data["pending"], {A:NAME, B:NAME})

    def test_persistent_store(self):
        import base64
        import hashlib
        from cryptography.exceptions import InvalidTag
        db = events.Journal("mock")
        doc = {}
        def request(path, body=None):
            if body is None:
                if not doc:
                    raise urllib.error.HTTPError('',404,'',{},None)
                return doc, 100
            self.assertEqual(body.get("sha"), doc.get("sha"))
            raw = base64.b64decode(body["content"])
            self.assertNotIn(NAME.encode(), raw)
            doc.update(content=body["content"],sha=hashlib.sha1(b"blob %d\0" % len(raw)+raw).hexdigest())
            return {"content":doc}, 100
        db.db.request = request
        self.store = db
        self.run_tick(True)
        successor = events.Journal("mock")
        successor.db.request = request
        self.store = successor
        self.assertEqual(self.run_tick()["tips"], {NAME:A})
        self.assertEqual(len(self.calls), 1)
        with self.assertRaises(InvalidTag):
            events.unseal(events.cipher("wrong", b"event-journal"), base64.b64decode(doc["content"]))

    def test_handoff(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, RUNNER_TEMP=tmp):
            events.handoff(self.run_tick(), 'test')
            with patch.object(fc,'api',side_effect=AssertionError):
                self.assertEqual(fc.source_branches('test'), events.rows({NAME:A}))
                plan = dict(branch='plan/001-a-test', qualification='QUALIFIED', qualified_sha=A[:7])
                self.assertEqual(fc.resolve_qualified_registry(dict(schema_version=1,plans={'a':plan}),
                                 'test',reuse=True)[plan['branch']], A)
            events.handoff(None, 'test')
            with self.assertRaises(RuntimeError):
                fc.source_branches('test')

    def test_comparisons(self):
        app.use_checks({})
        self.addCleanup(app.use_checks, None)
        with patch.object(app,'api',side_effect=[OSError(),{'status':'diverged'}]) as api:
            self.assertEqual(app.applicability('test', A, B), 'UNKNOWN')
            for _ in range(20):
                self.assertEqual(app.applicability('test', A, B), 'NOT_RECEIVED')
            self.assertEqual(api.call_count, 2)

    def test_schedule_relay(self):
        for event in ('workflow_dispatch', 'schedule', 'push'):
            self.assertFalse(events.commit_signal(event))
        self.assertTrue(events.commit_signal('issue_comment'))

    def test_intermediate_recovery(self):
        self.run_tick()
        self.tip = B
        mid, side = 'c'*40, 'd'*40
        def compare(base, tip):
            return dict(status='ahead', merge_base_commit=dict(sha=A), total_commits=3,
                        commits=[dict(sha=mid, parents=[dict(sha=A)]),
                                 dict(sha=side, parents=[dict(sha=A)]),
                                 dict(sha=B, parents=[dict(sha=mid), dict(sha=side)])])
        def outage(*args):
            raise OSError()
        events.acquire_events(self.store, True, False, self.discover, dict, outage)
        self.assertEqual(self.store.data['ranges'], [[NAME,A,B]])
        events.acquire_events(self.store, False, True, self.discover, dict, compare)
        self.assertEqual(set(self.store.data['pending']), {A,mid,B})
        self.assertEqual(self.store.data['ranges'], [])
        self.assertEqual(len(self.calls),2)

    def test_truncation(self):
        data = dict(ranges=[[NAME,A,B]],pending={})
        events.recover_ranges(data, lambda *_: dict(status='ahead',merge_base_commit=dict(sha=A),
                                                    commits=[],total_commits=251))
        self.assertEqual(data['review'], [[NAME,A,B]])
        self.assertEqual(data['pending'], {})
