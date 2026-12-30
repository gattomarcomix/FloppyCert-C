"""Staged worker bridge; not a dispatch or WESTA attestation."""
import hashlib, json, os, pathlib, subprocess, sys, tempfile
from fc011_patch_contract import resolve, require, public_fixture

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
    for path,key in [('registry/authorized_branches.json','registry_blob'),(m['path'],'preimage')]:
        require(git('hash-object',path)==m[key] == git('rev-parse','HEAD:'+path),key)
    registry=json.loads((trusted/'registry/authorized_branches.json').read_text())
    raw=resolve(row,selector,node,registry)
    public_fixture(m, (root / m['path']).read_bytes())
    with tempfile.TemporaryDirectory() as tmp:
        patch=pathlib.Path(tmp)/'candidate.patch'; patch.write_bytes(raw)
        require(git('apply','--numstat',str(patch)).splitlines()==['2\t2\t'+m['path']], 'patch scope')
        git('apply','--check',str(patch)); git('apply',str(patch))
        try:
            require(git('diff','--name-only')==m['path'],'diff scope')
            post=git('hash-object',m['path']); require(post==m['expected_postimage'],'expected_postimage mismatch')
            p=subprocess.run([sys.executable,'-B','-m','unittest','discover','-s','tools','-p','test_fc_alignment_guard.py','-k','LocalRemoteAdapterTests','-v'],cwd=root,env={'PATH':os.environ['PATH'],'PYTHONDONTWRITEBYTECODE':'1'},capture_output=True,text=True,timeout=60)
            import re
            ok=p.returncode==0 and bool(re.search(r'Ran [1-9][0-9]* tests?',p.stderr))
            result=dict(request_id=row.get('id'),head=m['expected_head'],live_head=live_head,workflow_sha=workflow_sha,request_revision=request_revision,postimage=post,preimage=m['preimage'],patch_sha256=hashlib.sha256(raw).hexdigest(),exit_code=p.returncode,passed=ok,publication_authorized=False,westa_attested=False)
            result.update(repository=node, run_id=int(os.environ['GITHUB_RUN_ID']),
                          attempt=int(os.environ['GITHUB_RUN_ATTEMPT']), job=os.environ['GITHUB_JOB'])
            require(result['run_id'] > 0 and result['attempt'] > 0 and result['job'] == 'dev-test', 'runner identity')
            receipt.write_text(json.dumps(result,indent=2)+'\n')
            require(ok,'test failure or empty selection')
            return result
        finally:
            git('restore','--worktree','--',m['path'])
