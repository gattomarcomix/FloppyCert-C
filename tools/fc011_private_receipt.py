"""Reconcile trusted completed Actions runs. Build evidence only, no promotion."""
import base64
import datetime as dt
import json
import os
import re
from pathlib import Path
from fc011_private_dispatch import (api, approval, check, deployment, INDEX,
                                    PIN, WORKFLOW, load_pinned_approval_index)
from fc_blob_identity import git_blob_sha


def reconcile(node, run, jobs, record, entry, digest):
    check(run['repository']['full_name'] == node == run['head_repository']['full_name'])
    check(run['event'] == 'workflow_dispatch' and run['path'] == WORKFLOW
          and run['head_branch'] == 'main' and run['run_attempt'] == 1
          and run['status'] == 'completed' and run['conclusion'] in ('success', 'failure'))
    check(record['state'] == 'AWAITING_EVIDENCE' and record['build'] in ('PASS', 'FAIL')
          and record['publication_authorized'] is False
          and record['revision'] == run['head_sha']
          and record['run_id'] == str(run['id'])
          and run['display_title'] == 'FC011 private ' + record['id']
          and record['deployment_sha256'] == digest == entry['deployment_sha256']
          and record['manifest_revision'] == entry['manifest_revision']
          and record['id'] == entry['scope']['request_id']
          and record['request_digest'] == entry['scope']['request_digest'])
    expected = 'success' if record['build'] == 'PASS' else 'failure'
    check(run['conclusion'] == expected)
    check(len(jobs) == 2 and {j['name'] for j in jobs} == {'check', 'build'})
    for job in jobs:
        check(job['run_id'] == run['id'] and job['run_attempt'] == 1
              and job['head_sha'] == run['head_sha'] and job['status'] == 'completed'
              and job['conclusion'] == (expected if job['name'] == 'build' else 'success'))
    job = next(j for j in jobs if j['name'] == 'build')
    steps = [s for s in job['steps'] if s['name'] == 'Validate, claim and build disposable candidate']
    check(len(steps) == 1 and steps[0]['conclusion'] == expected)
    return dict(record, job_id=job['id'], attempt=1, state='BUILD_VERIFIED' if record['build'] == 'PASS' else 'BUILD_FAIL_VERIFIED',
                westa='PENDING', promotion=False)


def main():
    env = os.environ
    node = env['GITHUB_REPOSITORY']
    check(re.fullmatch('gattomarcomix/FloppyCert(?:-[ABC])?', node))
    run_id = env['SOURCE_RUN']
    check(run_id.isdigit())
    root = '/repos/' + node
    def read(path):
        return api('GET', root + path, env['GH_TOKEN'])
    path = '/actions/runs/' + run_id
    run = read(path)
    check(str(run['id']) == run_id)
    rid = re.fullmatch(r'FC011 private ([A-Za-z0-9][A-Za-z0-9_.-]{0,99})', run['display_title'])[1]
    url = '/contents/registry/private-build/' + rid + '.json'
    item = read(url + '?ref=main')
    raw = base64.b64decode(item['content'])
    check(git_blob_sha(raw) == item['sha'])
    record = json.loads(raw)
    pin = api('GET', root + '/actions/variables/' + PIN, env['PIN_READ'])['value']
    check(pin == env[PIN])
    index = Path(INDEX).read_bytes()
    check(base64.b64decode(read('/contents/' + INDEX + '?ref=main')['content']) == index)
    digest = deployment()
    entry = approval(load_pinned_approval_index(index, pin)(rid), node, digest,
                     dt.datetime.now(dt.timezone.utc))
    jobs = read(path + '/attempts/1/jobs')
    check(jobs['total_count'] == 2)
    result = reconcile(node, run, jobs['jobs'], record, entry, digest)
    data = json.dumps(result, sort_keys=True).encode()
    saved = api('PUT', root + url, env['GH_TOKEN'], dict(message='FC011 verify private build',
                branch='main', sha=item['sha'], content=base64.b64encode(data).decode()))
    check(saved['content']['sha'] == git_blob_sha(data)
          and base64.b64decode(read(url + '?ref=main')['content']) == data)


if __name__ == '__main__':
    main()
