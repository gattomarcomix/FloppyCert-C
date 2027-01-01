import base64
import datetime as dt
import hashlib
import json
import os
import unittest
from unittest.mock import patch
import fc011_private_dispatch as bridge
import test_fc011_private_build as fixtures
from fc011_production_admission import request_digest
from fc_blob_identity import git_blob_sha


class Dispatch(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.PrivateBuild('test_temporary')
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.node = 'gattomarcomix/FloppyCert'
        m = self.fixture.m
        self.delta = base64.b64decode(m.pop('patch_base64'))
        m.pop('path')
        m['patch_blob'] = git_blob_sha(self.delta)
        self.entry = dict(node=self.node, authority='LINE 0', decision='APPROVED',
                          revoked=False, deployment_sha256=bridge.deployment(),
                          manifest_revision='a'*40, expires_at='2099-01-01T00:00:00Z',
                          scope=dict(self.fixture.scope, request_digest=request_digest(self.fixture.row)))

    def test_denials(self):
        for key, bad in [('authority', 'OWNER_PIN'), ('revoked', True), ('node', self.node+'-A'),
                         ('expires_at', '2000-01-01T00:00:00Z'), ('deployment_sha256', '0'*64)]:
            with self.subTest(key=key), patch.dict(self.entry, {key:bad}), self.assertRaises(ValueError):
                bridge.approval(self.entry, self.node, bridge.deployment(), dt.datetime.now(dt.timezone.utc))

    def test_claim_and_replay(self):
        raw = json.dumps(dict(schema_version=1, approvals=[self.entry])).encode()
        digest = hashlib.sha256(raw).hexdigest()
        state = {}
        def fake(method, path, token, body=None):
            if '/actions/variables/' in path:
                return dict(value=digest)
            if bridge.INDEX in path:
                return dict(content=base64.b64encode(raw).decode())
            if '/git/blobs/' in path:
                return dict(encoding='base64', content=base64.b64encode(self.delta).decode(),
                            sha=git_blob_sha(self.delta), size=len(self.delta))
            if '/git/ref/' in path:
                return dict(object=dict(sha=self.fixture.sha))
            if '/inbox/' in path:
                data = json.dumps(self.fixture.row).encode()
                return dict(type='file', path='inbox/LINE-0/demo.json', encoding='base64',
                            sha=git_blob_sha(data), content=base64.b64encode(data).decode())
            if '/private-build/' in path:
                if method == 'GET':
                    return state
                if body.get('sha') != state.get('sha'):
                    raise ValueError('replay')
                state.update(content=body['content'], sha=git_blob_sha(base64.b64decode(body['content'])))
                return dict(content=state)
            return dict(private=path.endswith('/FloppyC'), fork=False, full_name=path.split('/repos/')[1])
        def checkout(tmp, sha, token):
            import shutil
            shutil.copytree(self.fixture.root, tmp, dirs_exist_ok=True)
        env = dict(GITHUB_REPOSITORY=self.node, RID='demo', GITHUB_REF='refs/heads/main',
                   GITHUB_EVENT_NAME='workflow_dispatch', GITHUB_RUN_ATTEMPT='1', GITHUB_RUN_ID='123',
                   GITHUB_SHA='b'*40, GH_TOKEN='fake', PIN_READ='fake', 
                   SOURCE_READ='fake', FC011_APPROVAL_INDEX_SHA256=digest)
        with patch.dict(os.environ, env), patch.object(bridge, 'api', fake), patch.object(
                bridge, 'checkout', checkout), patch.object(bridge, 'INDEX', self.index(raw)), patch(
                'fc011_private_build.build', return_value=True) as runner:
            bridge.main()
            receipt = json.loads(base64.b64decode(state['content']))
            self.assertEqual(receipt['state'], 'AWAITING_EVIDENCE')
            self.assertEqual(receipt['build'], 'PASS')
            self.assertNotIn('patch_base64', str(receipt))
            with self.assertRaisesRegex(ValueError, 'replay'):
                bridge.main()
            runner.assert_called_once()

    def index(self, data):
        path = self.fixture.root / 'index.json'
        path.write_bytes(data)
        return str(path)

    def test_receipt(self):
        from fc011_private_receipt import reconcile
        meta = dict(full_name=self.node)
        run = dict(repository=meta, head_repository=meta, event='workflow_dispatch',
                   path=bridge.WORKFLOW, head_branch='main', run_attempt=1, status='completed',
                   conclusion='success', id=11, head_sha='b'*40, display_title='FC011 private demo')
        jobs = [dict(id=i, name=n, run_id=11, run_attempt=1, head_sha='b'*40, status='completed',
                     conclusion='success', steps=[dict(name='Validate, claim and build disposable candidate',
                     conclusion='success')]) for i,n in enumerate(['check','build'], 1)]
        record = dict(id='demo', state='AWAITING_EVIDENCE', build='PASS', revision='b'*40,
                      publication_authorized=False, run_id='11', deployment_sha256=bridge.deployment(),
                      request_digest=self.entry['scope']['request_digest'], manifest_revision='a'*40)
        def verify():
            return reconcile(self.node, run, jobs, record, self.entry, bridge.deployment())
        self.assertEqual(verify()['state'], 'BUILD_VERIFIED')
        for obj,key,bad in [(jobs[1],'steps',[]), (jobs[1],'conclusion','skipped'),
                            (run,'run_attempt',2), (run,'event','push'), (record,'run_id','12'),
                            (record,'request_digest','bad'), (record,'publication_authorized',True)]:
            with patch.dict(obj,{key:bad}), self.assertRaises(ValueError):
                verify()
