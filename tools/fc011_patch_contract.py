"""Optional FC011 extension. Admission is not dispatch authorization."""
import base64, hashlib, re
PATH='tools/test_fc_alignment_guard.py'
SELECTOR='patch_exec_alignment_fixture'
SCOPE='FloppyCert alignment code, tests and verified propagation only; no public certification dispatch'
NODES=frozenset(['gattomarcomix/FloppyCert', 'gattomarcomix/FloppyCert-A', 'gattomarcomix/FloppyCert-B', 'gattomarcomix/FloppyCert-C'])
def require(ok, reason):
    if not ok: raise ValueError(reason)
def resolve(row, selector, node, registry):
    if 'patch_exec' not in row:
        require(selector!=SELECTOR,'missing patch contract'); return None
    require(selector==SELECTOR and node in NODES,'selector/node')
    m=row['patch_exec']; require(isinstance(m,dict),'manifest')
    require(m.get('repository')==node and m.get('branch')=='main' and m.get('actor')=='FLOPPYCERT-ALIGNMENT','scope')
    require(m.get('publication_authorized') is False and m.get('path')==PATH,'publication/path')
    for k in ('expected_head','preimage','registry_blob','expected_postimage'):
        require(isinstance(m.get(k),str) and re.fullmatch('[0-9a-f]{40}',m[k]),k)
    require(m['expected_postimage'] != m['preimage'],'expected_postimage')
    require(row.get('sha')==m['expected_head'],'head binding')
    require('guard_blob' not in m,'obsolete manifest')
    matches=[a for a in registry['associations'] if a.get('actor')==m['actor'] and a.get('repository')==node]
    require(len(matches)==1 and matches[0].get('authorized_branches')==['main'] and matches[0].get('scope')==SCOPE and matches[0].get('authority'),'scope')
    raw=base64.b64decode(m['patch_base64'],validate=True)
    require(len(raw)==m.get('patch_size') and 0<len(raw)<=8192 and hashlib.sha256(raw).hexdigest()==m.get('patch_sha256'),'digest')
    return raw


def public_fixture(manifest, original):
    """Public diagnostic only: derive the complete two-line edit from public bytes."""
    import difflib
    from fc_blob_identity import git_blob_sha
    before = original.decode('utf-8').splitlines(True)
    require(len(before) >= 2 and git_blob_sha(original) == manifest['preimage'], 'fixture base')
    after = before.copy()
    anchor = '        reader, writer = guard.local_remote_adapters(repo, "token",\n'
    if anchor in before:
        start = before.index(anchor)
        stop = before.index('                "fc_remote_cas.remote_file_transaction") as transact:\n', start)
        after[start:stop+1] = before[start+2:stop+1] + ['    '+line for line in before[start:start+2]]
    else:
        start = before.index('class LocalRemoteAdapterTests(unittest.TestCase):\n')
        check = '            with self.assertRaisesRegex(ValueError, "NONLOCAL_TARGET"):\n'
        pos = before.index(check, start)
        require(before[pos+1:pos+4] == ['                reader(other, args[0])\n', check,
                                        '                writer(other, *args)\n'], 'fixture drift')
        for i in (pos, pos+2):
            after[i] = check.replace('NONLOCAL_TARGET', '^ALIGNMENT_NONLOCAL_TARGET$')
    delta = ''.join(difflib.unified_diff(before, after, 'a/'+PATH, 'b/'+PATH)).encode()
    require(manifest['path'] == PATH and manifest['publication_authorized'] is False
            and manifest['patch_base64'] == base64.b64encode(delta).decode()
            and manifest['expected_postimage'] == git_blob_sha(''.join(after).encode()),
            'public fixture mismatch')
