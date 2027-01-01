"""Publish immutable DEV_TEST evidence. Never execute artifact contents."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import zipfile

from fc011_production_scope import validate_scope

HUB = 'gattomarcomix/FloppyCert-C'
BOOT = 53154287270
PREFIX = 'registry/fc011-owner-requests/'
WORKFLOW = '.github/workflows/fc011-private-build-check.yml'


def require(ok):
    if not ok:
        raise ValueError('FC011 inconsistent evidence')


def unpack(data, digest):
    require(len(data) <= 16384 and 'sha256:' + hashlib.sha256(data).hexdigest() == digest)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        require(archive.namelist() == ['owner-receipt.json'])
        require(archive.infolist()[0].file_size <= 8192)
        return json.loads(archive.read('owner-receipt.json'))


def verify(run, jobs, artifact, raw, receipt, registry):
    row = json.loads(raw)
    rid = row['id']
    patch = row['patch_exec']
    sha = run['head_sha']
    require(re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,99}', rid)
            and run['repository']['full_name'] == HUB == run['head_repository']['full_name']
            and run['actor']['login'] == 'gattomarcomix' and run['event'] == 'push'
            and run['path'] == WORKFLOW and run['head_branch'] == 'main'
            and run['status'] == 'completed' and run['run_attempt'] == 1
            and run['head_commit']['message'].splitlines()[0] == 'FC011 owner DEV_TEST ' + rid)
    require(validate_scope(row['requester'], row['repository'], row['branch'], registry)
            and patch['request_id'] == rid and patch['actor'] == row['requester']
            and patch['publication_authorized'] is False
            and row['test'] == 'patch_exec_private_build')
    require(artifact['name'] == 'fc011-owner-receipt' and not artifact['expired']
            and artifact['workflow_run']['id'] == run['id']
            and artifact['workflow_run']['head_sha'] == sha)
    if run['id'] == BOOT:
        require(artifact['id'] == 18407996153 and artifact['digest'] ==
                'sha256:87822adc67b43d144ce43de24fce8f220d5bb54c63e5f052c05ad4dc2c2a503f')
    else:
        require(receipt['request_id'] == rid)
    require(receipt['run_id'] == str(run['id']) and receipt['revision'] == sha
            and receipt['service'] == row['service'] == 'DEV_TEST'
            and receipt['stage'] == 'completed' and receipt['publication_authorized'] is False
            and receipt['request_sha256'] == hashlib.sha256(raw).hexdigest()
            and receipt['source_sha'] == row['sha'] == patch['expected_head']
            and receipt['patch_sha256'] == patch['patch_sha256'])
    build = receipt['build']
    expected = {'PASS': 'success', 'FAIL': 'failure'}[build]
    require(run['conclusion'] == expected and len(jobs) == 2
            and {j['name'] for j in jobs} == {'synthetic', 'owner-build'})
    for job in jobs:
        require(job['run_id'] == run['id'] and job['head_sha'] == sha
                and job['run_attempt'] == 1 and job['status'] == 'completed'
                and job['conclusion'] == (expected if job['name'] == 'owner-build' else 'success'))
        if job['name'] == 'owner-build':
            require([s['conclusion'] for s in job['steps']
                     if s['name'] == 'Apply exact delta and build on disposable checkout'] == [expected])
    return dict(request_id=rid, requester=row['requester'], run_id=run['id'], revision=sha,
                artifact_id=artifact['id'], digest=artifact['digest'], source_sha=row['sha'],
                request_sha256=receipt['request_sha256'], build=build, publication_authorized=False,
                promotion=False, westa='PENDING', service='DEV_TEST')


def api(path, body=None, binary=False):
    cmd = ['gh', 'api', 'repos/' + HUB + path]
    if body is not None:
        cmd.extend(['--method', 'PUT', '--input', '-'])
    data = subprocess.check_output(cmd, input=None if body is None else json.dumps(body).encode(),
                                   timeout=40)
    return data if binary else json.loads(data)


def publish(result, call=api):
    path = '/contents/registry/fc011-owner-receipts/{requester}/{request_id}.json'.format(**result)
    raw = (json.dumps(result, sort_keys=True) + '\n').encode()
    try:
        # Without a blob SHA the Contents API can only create, never replace.
        call(path, dict(branch='main', message='FC011 receipt ' + result['request_id'],
                        content=base64.b64encode(raw).decode()))
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        pass  # Lost response or concurrent create: exact readback is mandatory.
    require(base64.b64decode(call(path + '?ref=main')['content']) == raw)


def main():
    require(os.environ['GITHUB_REPOSITORY'] == HUB)
    number = int(os.environ['SOURCE_RUN'])
    path = '/actions/runs/' + str(number)
    run = api(path)
    require(run['id'] == number and re.fullmatch('[a-f0-9]{40}', run['head_sha']))
    commit = api('/commits/' + run['head_sha'])
    file, = commit['files']
    require(file['status'] == 'added' and file['filename'].startswith(PREFIX))
    raw = base64.b64decode(api('/contents/' + file['filename'] + '?ref=' + run['head_sha'])['content'])
    row = json.loads(raw)
    require(file['filename'] == PREFIX + row['id'] + '.json'
            and [p['sha'] for p in commit['parents']] == [row['worker_parent']])
    art, = api(path + '/artifacts?name=fc011-owner-receipt')['artifacts']
    require(art['size_in_bytes'] <= 16384)
    data = api('/actions/artifacts/' + str(art['id']) + '/zip', binary=True)
    jobs = api(path + '/attempts/1/jobs')['jobs']
    publish(verify(run, jobs, art, raw, unpack(data, art['digest']),
                   json.loads(Path('registry/authorized_branches.json').read_bytes())))


if __name__ == '__main__':
    main()
