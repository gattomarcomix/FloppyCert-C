"""Private DEV_TEST bridge. No request bodies in public outputs."""
import base64
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.parse import quote
from urllib.request import build_opener, HTTPRedirectHandler, Request

from fc011_approval_provider import load_pinned_approval_index
from fc011_manifest_acquisition import acquire_manifest
from fc011_private_build import check, execute
from fc011_production_admission import admit
from fc011_devtest_queue import validate_queue

CHAT = 'gattomarcomix/FloppyChat'
SOURCE = 'gattomarcomix/FloppyC'
PIN = 'FC011_APPROVAL_INDEX_SHA256'
WORKFLOW = '.github/workflows/fc011-private-dispatch.yml'
INDEX = 'config/fc011_approval_index.json'


class Direct(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def api(method, path, token, body=None):
    check(token and path.startswith('/repos/gattomarcomix/'))
    req = Request('https://api.github.com' + path, method=method,
                  headers={'Authorization': 'Bearer ' + token, 'Accept': 'application/vnd.github+json'},
                  data=None if body is None else json.dumps(body).encode())
    with build_opener(Direct()).open(req, timeout=20) as response:
        return json.load(response)


def deployment():
    files = [WORKFLOW, 'registry/authorized_branches.json'] + [
        'tools/fc011_' + x + '.py' for x in ('private_dispatch', 'private_build',
        'production_scope', 'production_admission', 'approval_provider',
        'manifest_acquisition', 'devtest_queue')] + ['tools/fc_blob_identity.py']
    return hashlib.sha256(b''.join(hashlib.sha256(Path(p).read_bytes()).digest() for p in files)).hexdigest()


def approval(entry, node, digest, now):
    check(isinstance(entry, dict) and entry.get('authority') == 'LINE 0'
          and entry.get('decision') == 'APPROVED' and entry.get('revoked') is False
          and entry.get('node') == node and entry.get('deployment_sha256') == digest
          and re.fullmatch('[a-f0-9]{40}', entry['manifest_revision'])
          and dt.datetime.fromisoformat(entry['expires_at'].replace('Z', '+00:00')) > now)
    return entry


def checkout(tmp, sha, token):
    auth = base64.b64encode(('x-access-token:' + token).encode()).decode()
    env = dict(PATH=os.environ['PATH'], HOME=tmp, GIT_TERMINAL_PROMPT='0',
               GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_COUNT='1',
               GIT_CONFIG_KEY_0='http.https://github.com/.extraheader',
               GIT_CONFIG_VALUE_0='AUTHORIZATION: basic ' + auth)
    for args in (['init', '-q'], ['fetch', '--depth=1', '--no-tags',
                 'https://github.com/' + SOURCE + '.git', sha], ['checkout', '--detach', sha]):
        subprocess.run(['git'] + args, env=env, cwd=tmp, check=True, timeout=120,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main():
    env = os.environ
    node, rid = env['GITHUB_REPOSITORY'], env['RID']
    check(re.fullmatch('gattomarcomix/FloppyCert(?:-[ABC])?', node)
          and env['GITHUB_REF'] == 'refs/heads/main' and env['GITHUB_RUN_ATTEMPT'] == '1'
          and env['GITHUB_EVENT_NAME'] == 'workflow_dispatch'
          and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,99}', rid))
    root = '/repos/' + node
    token = env['GH_TOKEN']
    digest = deployment()
    raw = Path(INDEX).read_bytes()
    def lookup(key):
        pin = api('GET', root + '/actions/variables/' + PIN, env['PIN_READ'])['value']
        check(pin == env[PIN])
        live = api('GET', root + '/contents/' + INDEX + '?ref=main', token)
        check(base64.b64decode(live['content']) == raw)
        entry = load_pinned_approval_index(raw, pin)(key)
        return approval(entry, node, digest, dt.datetime.now(dt.timezone.utc))
    entry = lookup(rid)
    for repo, secret in [(CHAT, 'CHAT_READ'), (SOURCE, 'SOURCE_READ')]:
        meta = api('GET', '/repos/' + repo, env[secret])
        check(meta['private'] is True and meta['full_name'] == repo)
    rev = entry['manifest_revision']
    row = acquire_manifest(api, env['CHAT_READ'], 'inbox/LINE-0/' + rid + '.json', rev, rev)
    registry = json.loads(Path('registry/authorized_branches.json').read_bytes())
    check(admit(row, registry, lambda k: entry if k == rid else None))
    queue = {'requests': [row]}
    sha = row['sha']
    validate_queue(queue, rid, sha, 'patch_exec_private_build')
    def live(repo, branch):
        check(repo == SOURCE)
        return api('GET', '/repos/' + SOURCE + '/git/ref/heads/' + quote(branch, safe='/'),
                   env['SOURCE_READ'])['object']['sha']
    check(live(SOURCE, row['branch']) == sha)
    url = root + '/contents/registry/private-build/' + rid + '.json'
    record = dict(id=rid, run_id=env['GITHUB_RUN_ID'], revision=env['GITHUB_SHA'],
                  deployment_sha256=digest, state='CLAIMED', publication_authorized=False)
    def write(previous=None):
        data = json.dumps(record, sort_keys=True).encode()
        body = dict(branch='main', message='FC011 private build ' + record['state'],
                    content=base64.b64encode(data).decode())
        if previous:
            body['sha'] = previous
        version = api('PUT', url, token, body)['content']['sha']
        item = api('GET', url + '?ref=main', token)
        check(item['sha'] == version and base64.b64decode(item['content']) == data)
        return version
    claim = write()
    def fenced(key):
        check(api('GET', url + '?ref=main', token)['sha'] == claim)
        return lookup(key)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            checkout(tmp, sha, env['SOURCE_READ'])
            result = execute(tmp, queue, rid, sha, registry, fenced, live)
        check(fenced(rid) == entry and live(SOURCE, row['branch']) == sha)
        record.update(state='AWAITING_EVIDENCE', build=result)
    except Exception:
        record.update(state='HOLD')
        raise
    finally:
        write(claim)
    check(result == 'PASS')


if __name__ == '__main__':
    try:
        main()
    except Exception:
        raise SystemExit('FC011 private build incomplete or rejected') from None
