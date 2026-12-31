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
    require(m.get('publication_authorized') is False and (general(m) or m.get('path')==PATH),'publication/path')
    for k in ('expected_head','preimage','registry_blob','expected_postimage'):
        require(isinstance(m.get(k),str) and re.fullmatch('[0-9a-f]{40}',m[k]),k)
    require(m['expected_postimage'] != m['preimage'],'expected_postimage')
    require(row.get('sha')==m['expected_head'],'head binding')
    require('guard_blob' not in m,'obsolete manifest')
    matches=[a for a in registry['associations'] if a.get('actor')==m['actor'] and a.get('repository')==node]
    require(len(matches)==1 and matches[0].get('authorized_branches')==['main'] and matches[0].get('scope')==SCOPE and matches[0].get('authority'),'scope')
    raw=base64.b64decode(m['patch_base64'],validate=True)
    require(len(raw)==m.get('patch_size') and 0<len(raw)<=(65536 if general(m) else 8192) and hashlib.sha256(raw).hexdigest()==m.get('patch_sha256'),'digest')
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


def general(m):
    if 'patch_version' not in m:
        return False
    require(type(m['patch_version']) is int and m['patch_version'] == 2, 'patch version')
    require(type(m.get('path')) is str and
            re.fullmatch(r'tools/(?:test_)?fc_alignment_[a-z0-9_]+\.py', m['path']), 'alignment path')
    return True


def verified_image(m, original):
    """Apply a bounded UTF-8 unified delta at exact offsets without filesystem access."""
    from fc_blob_identity import git_blob_sha
    if not general(m):
        public_fixture(m, original)
        return None
    require(m['publication_authorized'] is False and len(original) <= 524288
            and git_blob_sha(original) == m['preimage'], 'patch base')
    raw = base64.b64decode(m['patch_base64'], validate=True)
    require(0 < len(raw) <= 65536 and type(m['patch_size']) is int and len(raw) == m['patch_size']
            and hashlib.sha256(raw).hexdigest() == m['patch_sha256'], 'patch digest')
    for data in (raw, original):
        data.decode('utf-8')
        require(data.endswith(b'\n') and b'\0' not in data and b'\r' not in data, 'text required')
    source = original.splitlines(True)
    lines = raw.splitlines(True)
    name = m['path'].encode()
    require(lines[:2] == [b'--- a/'+name+b'\n', b'+++ b/'+name+b'\n'], 'single file headers')
    out, pos, i, count = [], 0, 2, 0
    while i < len(lines):
        match = re.fullmatch(rb'@@ -([0-9]{1,6})(?:,([0-9]{1,6}))? \+([0-9]{1,6})(?:,([0-9]{1,6}))? @@[^\n]*\n', lines[i])
        require(match is not None, 'hunk header')
        a, n, b, k = (int(x or b'1') for x in match.groups())
        start = a - int(n != 0)
        require(pos <= start <= len(source), 'overlapping or invalid offset')
        out.extend(source[pos:start])
        require(len(out) == b - int(k != 0), 'post offset')
        pos, i, added, changed = start, i+1, 0, False
        while i < len(lines) and not lines[i].startswith(b'@@ '):
            tag, value = lines[i][:1], lines[i][1:]
            require(tag in (b' ', b'+', b'-'), 'hunk line')
            if tag != b'+':
                require(pos < len(source) and value == source[pos], 'context mismatch')
                pos += 1
            if tag != b'-':
                out.append(value)
                added += 1
            changed |= tag != b' '
            i += 1
        require(changed and pos == start+n and added == k, 'hunk length')
        count += 1
    result = b''.join(out + source[pos:])
    require(count and result and result != original and len(result) <= 524288
            and git_blob_sha(result) == m['expected_postimage'], 'patch postimage')
    return result


def build_delta(path, before, after):
    """Create the public v2 delta fields. Caller supplies identity and G3 bindings."""
    import difflib
    from fc_blob_identity import git_blob_sha
    raw = ''.join(difflib.unified_diff(before.decode().splitlines(True), after.decode().splitlines(True),
                                       'a/'+path, 'b/'+path)).encode()
    fields = dict(patch_version=2, path=path, publication_authorized=False,
                  preimage=git_blob_sha(before), expected_postimage=git_blob_sha(after),
                  patch_base64=base64.b64encode(raw).decode(), patch_size=len(raw),
                  patch_sha256=hashlib.sha256(raw).hexdigest())
    require(verified_image(fields, before) == after, 'delta round trip')
    return fields
