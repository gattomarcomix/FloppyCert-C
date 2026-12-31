"""Staged worker bridge; not a dispatch or WESTA attestation."""
import hashlib, json, os, pathlib, subprocess, sys, tempfile
from fc011_patch_contract import resolve, require, verified_image


def isolated(root, m, image, tmp):
    """Only public alignment dependencies enter the container. Never mount the checkout."""
    import re, uuid
    case = pathlib.Path(tmp)/'case'
    case.mkdir()
    files = ['config/fc_fleet.json'] + ['tools/'+n+'.py' for n in (
        'fc_blob_acquisition','fc_blob_identity','fc_federated_identity','fc_registry',
        'fc_generation','fc_generation_record','fc_writer_fence','fc_remote_cas','fc_sync_event')]
    files += [str(p.relative_to(root)) for pattern in ('fc_alignment_*.py','test_fc_alignment_*.py')
              for p in (root/'tools').glob(pattern)]
    require(m['path'] in files, 'missing alignment target')
    for path in files:
        src = root/path
        require(src.is_file() and src.resolve() == src, 'nonregular source')
        dest = case/path
        dest.parent.mkdir(exist_ok=True)
        dest.write_bytes(image if path == m['path'] else src.read_bytes())
        dest.chmod(0o444)
    for folder in (case, case/'tools', case/'config'):
        folder.chmod(0o755)
    name = 'fc011-'+uuid.uuid4().hex
    cmd = ['docker','run','--rm','--name',name,'--network=none','--read-only',
           '--user=65534:65534','--cap-drop=ALL','--security-opt=no-new-privileges',
           '--pids-limit=64','--memory=512m','--cpus=1','--ulimit','nofile=256:256',
           '--tmpfs','/tmp:rw,noexec,nosuid,size=32m','--mount','type=bind,src='+str(case)+',dst=/case,readonly',
           '--workdir=/case','python:3.12-slim','python','-IB','-m','unittest','discover',
           '-s','tools','-p','test_fc_alignment_*.py']
    # Drop all candidate output except a bounded unittest summary.
    with tempfile.TemporaryFile() as log:
        try:
            proc = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=log, timeout=150)
        except subprocess.TimeoutExpired:
            subprocess.run(['docker','rm','-f',name], capture_output=True, timeout=15)
            raise
        log.seek(max(0, log.tell()-2048))
        summary = log.read()
    tests = re.search(rb'\nRan ([1-9][0-9]*) tests? in [0-9.]+s\n\nOK\s*$',summary)
    require(proc.returncode == 0 and tests and int(tests[1]) >= 88, 'isolated suite failed or incomplete')
    print('PATCH_EXEC_V2 isolated alignment tests passed:', int(tests[1]))
    return proc.returncode


def execute(row, selector, node, root, live_head, receipt, *, workflow_root=None, workflow_sha=None, request_revision=None):
    root = pathlib.Path(root).resolve()
    receipt = pathlib.Path(receipt).resolve()
    require(not receipt.is_relative_to(root), 'receipt inside candidate')
    def git(*args):
        return subprocess.check_output(['git', *args], cwd=root).decode().strip()
    if 'patch_exec' not in row and selector != 'patch_exec_alignment_fixture':
        return None
    m = row['patch_exec']
    require(workflow_root is not None, 'missing trusted workflow checkout')
    trusted = pathlib.Path(workflow_root).resolve()
    def trusted_git(*args):
        return subprocess.check_output(['git', *args], cwd=trusted).decode().strip()
    require(trusted != root, 'candidate aliases workflow')
    require(live_head == workflow_sha == trusted_git('rev-parse','HEAD'), 'workflow HEAD drift')
    require(request_revision == workflow_sha, 'request revision drift')
    require(not trusted_git('status','--porcelain','--untracked-files=all'), 'dirty workflow checkout')
    queue = json.loads(trusted_git('show', request_revision + ':registry/fc011_requests.json'))
    matches = [r for r in queue['requests'] if r.get('id') == row.get('id')]
    require(len(matches) == 1 and matches[0] == row, 'request snapshot mismatch')
    require(row.get('sha') == m['expected_head'] == git('rev-parse','HEAD'), 'candidate HEAD drift')
    trusted_git('merge-base','--is-ancestor',m['expected_head'],workflow_sha)
    for path,key in [('registry/authorized_branches.json','registry_blob')]:
        require(trusted_git('rev-parse','HEAD:'+path) == trusted_git('hash-object',path) == m[key], 'live '+key)
    require(not git('status','--porcelain','--untracked-files=all'), 'dirty checkout')
    registry=json.loads((trusted/'registry/authorized_branches.json').read_text())
    raw=resolve(row,selector,node,registry)
    require((root/m['path']).resolve() == root/m['path'], 'symlink target')
    for path,key in [('registry/authorized_branches.json','registry_blob'),(m['path'],'preimage')]:
        require(git('hash-object',path)==m[key] == git('rev-parse','HEAD:'+path),key)
    image = verified_image(m, (root / m['path']).read_bytes())
    with tempfile.TemporaryDirectory() as tmp:
        if image is not None:
            from fc_blob_identity import git_blob_sha
            post = git_blob_sha(image)
            code = isolated(root, m, image, tmp)
            ok = code == 0
        else:
            patch=pathlib.Path(tmp)/'candidate.patch'; patch.write_bytes(raw)
            require(git('apply','--numstat',str(patch)).splitlines()==['2\t2\t'+m['path']], 'patch scope')
            git('apply','--check',str(patch)); git('apply',str(patch))
            try:
                require(git('diff','--name-only')==m['path'],'diff scope')
                post=git('hash-object',m['path']); require(post==m['expected_postimage'],'expected_postimage mismatch')
                p=subprocess.run([sys.executable,'-B','-m','unittest','discover','-s','tools','-p','test_fc_alignment_guard.py','-k','LocalRemoteAdapterTests','-v'],cwd=root,env={'PATH':os.environ['PATH'],'PYTHONDONTWRITEBYTECODE':'1'},capture_output=True,text=True,timeout=60)
                import re
                ok=p.returncode==0 and bool(re.search(r'Ran [1-9][0-9]* tests?',p.stderr))
                code = p.returncode
            finally:
                git('restore','--worktree','--',m['path'])
        result=dict(request_id=row.get('id'),head=m['expected_head'],live_head=live_head,workflow_sha=workflow_sha,request_revision=request_revision,postimage=post,preimage=m['preimage'],patch_sha256=hashlib.sha256(raw).hexdigest(),exit_code=code,passed=ok,publication_authorized=False,westa_attested=False)
        result.update(repository=node, run_id=int(os.environ['GITHUB_RUN_ID']),
                      attempt=int(os.environ['GITHUB_RUN_ATTEMPT']), job=os.environ['GITHUB_JOB'])
        require(result['run_id'] > 0 and result['attempt'] > 0 and result['job'] == 'dev-test', 'runner identity')
        receipt.write_text(json.dumps(result,indent=2)+'\n')
        require(ok,'test failure or empty selection')
        return result
