"""Owner-requested read-only DEV_TEST. An owner push binds exactly one delta and worker."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import quote

from fc011_private_dispatch import api, checkout, delta_object, SOURCE
from fc011_private_build import check, git, isolated_build
from fc011_production_scope import validate_scope
from fc011_production_admission import admit_owner_ingress

OWNER = 'gattomarcomix'
HUB = OWNER + '/FloppyCert-C'
REQUEST = 'registry/fc011-owner-build.json'


def validate(event, env, request, registry):
    check(env['GITHUB_ACTOR'] == event['sender']['login'] == OWNER
          and env['GITHUB_REPOSITORY'] == event['repository']['full_name'] == HUB
          and event['repository']['owner']['id'] == event['sender']['id']
          and event['repository']['fork'] is False and event['repository']['private'] is False
          and env['GITHUB_RUN_ATTEMPT'] == '1' and env['GITHUB_EVENT_NAME'] == 'push'
          and event['ref'] == 'refs/heads/main' and event['forced'] is False
          and event['after'] == env['GITHUB_SHA'] and env['GITHUB_WORKFLOW_SHA'] == event['after']
          and request['worker_parent'] == event['before'])
    check(request['service'] == 'DEV_TEST' and request['test'] == 'patch_exec_private_build'
          and request['requester'] == OWNER and request['publication_authorized'] is False
          and re.fullmatch('[a-f0-9]{40}', request['expected_head'])
          and request['patch_repository'] in (SOURCE, 'gattomarcomix/FloppyChat')
          and validate_scope(request['branch_owner'], SOURCE, request['branch'], registry)
          and request['repository'] == SOURCE and re.fullmatch('[a-f0-9]{64}', request['patch_sha256']))
    return True


def rehydrate(root, m):
    """Expand a public comment-only append from a private base, retaining exact unified-diff identity."""
    import difflib
    from fc_blob_identity import git_blob_sha
    check(re.fullmatch(r'/\* [A-Za-z0-9 ._-]{1,80} \*/', m['append_comment']))
    hits = [x for x in git(root, 'ls-tree', '-r', '-z', 'HEAD').split(b'\0')
            if x.startswith(b'100644 blob ' + m['preimage'].encode() + b'\t')]
    check(len(hits) == 1)
    name = hits[0].split(b'\t',1)[1]
    check(name.endswith((b'.c',b'.h')))
    before = git(root, 'cat-file', 'blob', m['preimage'])
    check(before.endswith(b'\n') and len(before) <= 524288)
    after = before + m['append_comment'].encode() + b'\n'
    check(git_blob_sha(after) == m['expected_postimage'])
    delta = b''.join(difflib.diff_bytes(difflib.unified_diff, before.splitlines(True),
                     after.splitlines(True), fromfile=b'a/'+name, tofile=b'b/'+name))
    check(git_blob_sha(delta) == m['patch_blob'] and hashlib.sha256(delta).hexdigest() == m['patch_sha256'])
    return delta


def main():
    env = os.environ
    stage = 'identity'
    result = dict(run_id=env['GITHUB_RUN_ID'], revision=env['GITHUB_SHA'], publication_authorized=False,
                  service='DEV_TEST', build='NOT_RUN')
    try:
        event = json.loads(Path(env['GITHUB_EVENT_PATH']).read_bytes())
        changed = git('.', 'diff', '--name-only', '-z', 'HEAD^', 'HEAD').split(b'\0')
        check(len(changed) == 2 and changed[1] == b'')
        request_path = changed[0].decode('ascii')
        check(re.fullmatch(r'registry/fc011-owner-requests/[A-Za-z0-9][A-Za-z0-9_.-]{0,99}\.json', request_path))
        raw = Path(request_path).read_bytes()
        m = json.loads(raw)
        registry = json.loads(Path('registry/authorized_branches.json').read_bytes())
        check(git('.', 'rev-parse', 'HEAD^').strip().decode() == event['before'])
        check(git('.', 'diff', '--name-only', '-z', 'HEAD^', 'HEAD') == request_path.encode()+b'\0')
        if 'patch_exec' in m:
            row = m
            result['request_id'] = row['id']
            check(request_path == 'registry/fc011-owner-requests/' + row['id'] + '.json')
            check(row['worker_parent'] == event['before'])
            check(git('.', 'diff', '--diff-filter=A', '--name-only', '-z', 'HEAD^', 'HEAD') == request_path.encode()+b'\0')
            def authorized():
                return admit_owner_ingress(row, registry, event, env)
            m = row['patch_exec']
            check('append_comment' not in m and 'patch_base64' not in m and 'path' not in m)
        else:
            check(request_path == REQUEST)
            def authorized():
                return validate(event, env, m, registry)
        check(authorized())
        result.update(request_sha256=hashlib.sha256(raw).hexdigest(),
                      patch_sha256=m['patch_sha256'], source_sha=m['expected_head'])
        stage = 'source'
        def live(repo, branch):
            check(repo == SOURCE)
            return api('GET', '/repos/'+SOURCE+'/git/ref/heads/'+quote(branch, safe='/'),
                       env['SOURCE_READ'])['object']['sha']
        meta = api('GET', '/repos/'+SOURCE, env['SOURCE_READ'])
        check(meta['private'] is True and meta['full_name'] == SOURCE and meta['fork'] is False)
        check(live(SOURCE, m['branch']) == m['expected_head'])
        delta = None
        if 'append_comment' not in m:
            stage = 'delta'
            obj = delta_object(m, env, HUB)
            check(obj['encoding'] == 'base64' and obj['sha'] == m['patch_blob'] and obj['size'] == m['patch_size'])
            delta = base64.b64decode(''.join(obj['content'].split()), validate=True)
        stage = 'checkout'
        with tempfile.TemporaryDirectory() as tmp:
            checkout(tmp, m['expected_head'], env['SOURCE_READ'])
            if delta is None:
                stage = 'delta-reconstruction'
                delta = rehydrate(tmp, m)
            stage = 'apply-and-build'
            result['build'] = isolated_build(tmp, m['expected_head'], m, delta, live, authorized)
        stage = 'head-recheck'
        check(live(SOURCE, m['branch']) == m['expected_head'])
        stage = 'completed'
        check(result['build'] == 'PASS')
    except Exception:
        raise SystemExit('FC011 stopped at ' + stage) from None
    finally:
        result['stage'] = stage
        Path('owner-receipt.json').write_text(json.dumps(result, sort_keys=True))
        print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
