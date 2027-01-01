import base64
import hashlib
import io
import json
from pathlib import Path
import subprocess
import unittest
import zipfile

from fc011_owner_receipt import HUB, WORKFLOW, publish, unpack, verify


def fixture():
    raw = json.dumps(dict(id='demo', requester='LINE-1', repository='gattomarcomix/FloppyC',
                          branch='line/1-core', service='DEV_TEST', test='patch_exec_private_build',
                          sha='c'*40, patch_exec=dict(request_id='demo', actor='LINE-1',
                          publication_authorized=False, expected_head='c'*40, patch_sha256='e'*64))).encode()
    row = json.loads(raw)
    registry = json.loads(Path('registry/authorized_branches.json').read_bytes())
    repo = dict(full_name=HUB)
    run = dict(repository=repo, head_repository=repo, actor=dict(login='gattomarcomix'),
               id=123, head_sha='a'*40, event='push', status='completed', conclusion='success',
               run_attempt=1, head_branch='main', path=WORKFLOW,
               head_commit=dict(message='FC011 owner DEV_TEST ' + row['id']))
    jobs = [dict(name=name, run_id=123, head_sha='a'*40, run_attempt=1, status='completed',
                 conclusion='success', steps=[dict(name='Apply exact delta and build on disposable checkout',
                                                   conclusion='success')]) for name in ('synthetic','owner-build')]
    art = dict(workflow_run=run, id=1, expired=False, name='fc011-owner-receipt', digest='sha256:'+'1'*64)
    receipt = dict(request_id=row['id'], revision='a'*40, run_id='123', service='DEV_TEST',
                   build='PASS', stage='completed', publication_authorized=False,
                   request_sha256=hashlib.sha256(raw).hexdigest(), source_sha=row['sha'],
                   patch_sha256=row['patch_exec']['patch_sha256'])
    return run, jobs, art, raw, receipt, registry


class Evidence(unittest.TestCase):
    def test_delivery(self):
        result = verify(*fixture())
        self.assertFalse(result['promotion'])
        state = {}
        def call(path, body=None):
            if body:
                if state:
                    raise subprocess.CalledProcessError(1, 'gh')
                state.update(body)
            return state
        publish(result, call)
        publish(result, call)
        with self.assertRaises(ValueError):
            publish(dict(result, build='FAIL'), call)
        self.assertEqual(json.loads(base64.b64decode(state['content'])), result)

    def test_fail(self):
        args = fixture()
        args[0]['conclusion'] = args[1][1]['conclusion'] = args[1][1]['steps'][0]['conclusion'] = 'failure'
        args[4]['build'] = 'FAIL'
        self.assertEqual(verify(*args)['build'], 'FAIL')

    def test_denials(self):
        for index, key, value in [(0,'run_attempt',2),(0,'head_branch','dev'),(2,'expired',True),
                                  (4,'request_id','wrong'),(4,'source_sha','wrong'),(4,'stage','source'),
                                  (4,'publication_authorized',True),(4,'request_sha256','bad'),(4,'build','FAIL')]:
            args = fixture()
            args[index][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify(*args)

    def test_zip(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as archive:
            archive.writestr('owner-receipt.json', '{}')
        data = buf.getvalue()
        self.assertEqual(unpack(data, 'sha256:'+hashlib.sha256(data).hexdigest()), {})
        with self.assertRaises(ValueError):
            unpack(data, 'sha256:bad')
