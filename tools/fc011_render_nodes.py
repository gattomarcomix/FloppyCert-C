"""Run after editing FC011 profiles with --render, then review both YAML diffs."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HUB = 'gattomarcomix/FloppyCert'
TERM = r"github\.repository == '[A-Za-z0-9._/-]+'"
GROUP = re.compile(r"(?<=github\.ref == 'refs/heads/main' && )\("+TERM+r"(?: \|\| "+TERM+r")*\)")


def unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError('duplicate configuration key')
    return result


def render(template, profiles):
    if not isinstance(profiles, dict) or HUB not in profiles:
        raise ValueError('missing hub')
    if len(set(n.lower() for n in profiles)) != len(profiles):
        raise ValueError('duplicate node')
    for n, profile in profiles.items():
        if not re.fullmatch(re.escape(HUB.split('/')[0])+r'/[A-Za-z0-9_][A-Za-z0-9._-]{0,99}', n):
            raise ValueError('invalid repository')
        if not isinstance(profile, dict) or not isinstance(profile.get('dev_test_selectors'), list):
            raise ValueError('invalid profile')
    group = '('+' || '.join("github.repository == '"+n+"'" for n in sorted(profiles))+')'
    result, count = GROUP.subn(group, template)
    if count != 1:
        raise ValueError('unexpected selector layout')
    return result


def main():
    if sys.argv[1:] not in ([], ['--render']):
        raise SystemExit('usage: fc011_render_nodes.py [--render]')
    paths = [ROOT / '.github/workflows/fc011-devtest.yml',
             ROOT / 'tools/fc011_devtest_universal.draft.yml']
    original = paths[0].read_bytes()
    if original != paths[1].read_bytes():
        raise ValueError('workflow and draft differ')
    data = json.loads((ROOT / 'config/fc011_node_profiles.json').read_bytes(), object_pairs_hook=unique)
    if data['schema_version'] != 1:
        raise ValueError('profile version')
    profiles = data['profiles']
    expected = render(original.decode(), profiles)
    # A new ordinary profile never grants PATCH_EXEC admission.
    allowed = json.loads((ROOT / 'config/fc011_patch_nodes.json').read_bytes())
    if (type(allowed) is not list or any(type(n) is not str or n not in profiles for n in allowed)
            or len(allowed) != len(set(allowed))):
        raise ValueError('invalid PATCH_EXEC membership')
    contract = ROOT / 'tools/fc011_patch_contract.py'
    source = contract.read_text()
    assignment = 'NODES=frozenset(' + repr(sorted(allowed)) + ')'
    updated, count = re.subn(r'^NODES=frozenset\(\[.*\]\)$', assignment, source, flags=re.M)
    if count != 1:
        raise ValueError('unexpected PATCH_EXEC layout')
    if updated != source and len(sys.argv) == 1:
        raise SystemExit('PATCH_EXEC drift: review policy and run --render')
    demo = HUB.split('/')[0]+'/East19'
    trial = render(expected, {HUB: profiles[HUB], demo: profiles[HUB]})
    if demo not in trial or render(trial, profiles) != expected:
        raise ValueError('round trip')
    if expected.encode() != original:
        if len(sys.argv) == 1:
            raise SystemExit('FC011 drift: run python3 -IB tools/fc011_render_nodes.py --render')
        for path in paths:
            path.write_bytes(expected.encode())
    if updated != source:
        contract.write_text(updated)
    print('PATCH_EXEC_MEMBERSHIP_PASS', len(allowed))
    print('FC011_NODE_PROFILES_PASS', len(profiles))


if __name__ == '__main__':
    main()
