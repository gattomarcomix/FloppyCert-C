"""Run the real FC011 worker on synthetic, disposable repositories only."""
import base64, difflib, hashlib, json, os, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import floppycert_package_v2 as package
from fc_blob_acquisition import acquire_verified_stream
from fc_blob_identity import git_blob_sha
from fc011_patch_contract import PATH, SELECTOR, SCOPE, NODES, require
from fc011_patch_worker import execute

FIXTURE = '''import unittest
from unittest.mock import patch
import fixture_guard as guard
class LocalRemoteAdapterTests(unittest.TestCase):
    def test_isolation(self):
        repo = "fixture"
        reader, writer = guard.local_remote_adapters(repo, "token",
                                                     checkout_verified=True)
        with patch("fc_remote_cas.observe_remote_file") as observe, patch(
                "fc_remote_cas.remote_file_transaction") as transact:
            reader()
            writer()
            observe.assert_called_once_with()
            transact.assert_called_once_with()
'''


def git(root, *args):
    return subprocess.check_output(['git', '-c', 'core.hooksPath=/dev/null',
        '-c', 'user.name=Fixture', '-c', 'user.email=fixture@localhost',
        *args], cwd=root, text=True).strip()


def check(root, node):
    require(node in NODES, 'node outside patch policy')
    trusted, candidate = root/'trusted', root/'candidate'
    trusted.mkdir()
    git(trusted, 'init', '-q', '--template=')
    (trusted/'tools').mkdir()
    (trusted/'registry').mkdir()
    (trusted/PATH).write_text(FIXTURE)
    (trusted/'tools/fc_remote_cas.py').write_text('observe_remote_file = remote_file_transaction = None\n')
    (trusted/'tools/fixture_guard.py').write_text(
        'def local_remote_adapters(*args, **kwargs):\n'
        '    from fc_remote_cas import observe_remote_file, remote_file_transaction\n'
        '    return observe_remote_file, remote_file_transaction\n')
    reg = 'registry/authorized_branches.json'
    actor = 'FLOPPYCERT-ALIGNMENT'
    (trusted/reg).write_text(json.dumps(dict(associations=[dict(actor=actor,
        repository=node, authorized_branches=['main'], scope=SCOPE, authority='fixture')])))
    git(trusted, 'add', '.')
    git(trusted, 'commit', '-qm', 'fixture')
    base = git(trusted, 'rev-parse', 'HEAD')
    git(root, 'clone', '-q', '--no-local', str(trusted), str(candidate))
    before = FIXTURE.splitlines(True)
    i = next(i for i, line in enumerate(before) if 'reader, writer =' in line)
    after = before[:i]+before[i+2:i+4]+['    '+x for x in before[i:i+2]]+before[i+4:]
    delta = ''.join(difflib.unified_diff(before, after, 'a/'+PATH, 'b/'+PATH)).encode()
    (root/'source').mkdir()
    (root/'source/change.patch').write_bytes(delta)
    key = os.urandom(32)
    meta = package.pack(root/'source', root/'sealed', key, base)
    raw = (root/'sealed').read_bytes()
    encoded = base64.b64encode(raw).decode()
    pages = [encoded[i:i+37] for i in range(0, len(encoded), 37)]
    with acquire_verified_stream(pages, git_blob_sha(raw), len(raw)) as stream:
        (root/'received').write_bytes(stream.read())
    package.unpack(root/'received', root/'restored', key, base, meta['ciphertext_sha256'])
    received = (root/'restored/change.patch').read_bytes()
    require(received == delta, 'transport')
    manifest = dict(repository=node, branch='main', actor=actor, publication_authorized=False,
        path=PATH, expected_head=base, registry_blob=git(trusted,'rev-parse','HEAD:'+reg),
        preimage=git_blob_sha(FIXTURE.encode()), expected_postimage=git_blob_sha(''.join(after).encode()),
        patch_sha256=hashlib.sha256(delta).hexdigest(), patch_size=len(delta),
        patch_base64=base64.b64encode(received).decode())
    row = dict(id='fixture', sha=base, patch_exec=manifest)
    (trusted/'registry/fc011_requests.json').write_text(json.dumps(dict(requests=[row])))
    git(trusted,'add','registry')
    git(trusted,'commit','-qm','queue fixture')
    head = git(trusted,'rev-parse','HEAD')
    receipt = root/'receipt.json'
    def run(revision):
        return execute(row, SELECTOR, node, candidate, head, receipt,
                       workflow_root=trusted, workflow_sha=head, request_revision=revision)
    try:
        run(base)
    except ValueError as exc:
        require(str(exc)=='request revision drift' and not receipt.exists(), 'revision rejection')
    else:
        raise AssertionError('stale request accepted')
    result = run(head)
    require(result == json.loads(receipt.read_text()) and result['passed'] is True
            and result['repository']==node and result['publication_authorized'] is False
            and result['westa_attested'] is False, 'receipt')
    require(not git(candidate,'status','--porcelain') and (candidate/PATH).read_text()==FIXTURE,'restore')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp), os.environ['GITHUB_REPOSITORY'])
    require(not Path(tmp).exists(), 'cleanup')
    print('PATCH_EXEC_WORKER_FIXTURE_PASS')
