"""Passive REST telemetry; no network operations or credential disclosure."""
import json
import os
import time
import urllib.error
from collections import Counter
from contextlib import contextmanager
from urllib.parse import urlsplit

ALIASES = ('GITHUB_TOKEN', 'FLOPPYC_REPO_TOKEN', 'FLOPPYCERT_DISPATCH_TOKEN',
           'FLOPPYCHAT_TOKEN', 'FC011_PIN_READ_TOKEN')


def aliases(token):
    return [k for k in ALIASES if token and os.getenv(k) == token] or ['unknown']


def emit(event):
    path = os.getenv('FC_API_BUDGET_FILE')
    if not path:
        return
    try:
        raw = (json.dumps(event, sort_keys=True) + '\n').encode()
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            if os.write(fd, raw) != len(raw):
                raise OSError('short telemetry write')
        finally:
            os.close(fd)
    except Exception:
        print('FC_API_BUDGET_WRITE_FAILED', file=__import__('sys').stderr)


def warn():
    try:
        print('FC_API_BUDGET_OBSERVATION_FAILED', file=__import__('sys').stderr)
    except Exception:
        pass


@contextmanager
def observe(component, request, token):
    """Observe transport without altering its return or exception."""
    try:
        if not os.getenv('FC_API_BUDGET_FILE'):
            event = None
        else:
            parts = urlsplit(request.full_url).path.split('/')
            event = dict(component=component, credentials=aliases(token),
                         node=os.getenv('GITHUB_REPOSITORY'), run=os.getenv('GITHUB_RUN_ID'),
                         trigger=os.getenv('GITHUB_EVENT_NAME'), method=request.get_method(),
                         repository='/'.join(parts[2:4]) if parts[1:2] == ['repos'] else None)
            start = time.monotonic()
    except Exception:
        warn()
        event = None
    if event is None:
        yield lambda resp: None
        return

    def response(resp):
        try:
            event['status'] = getattr(resp, 'code', getattr(resp, 'status', None))
            event['observed_ns'] = time.time_ns()
            headers = getattr(resp, 'headers', None) or {}
            event['quota'] = {k.lower(): headers.get('X-RateLimit-' + k)
                              for k in ('Resource', 'Limit', 'Remaining', 'Used', 'Reset')}
        except Exception:
            event['telemetry_error'] = 'response_unavailable'
            warn()
    try:
        yield response
    except BaseException as exc:
        event['error'] = type(exc).__name__
        if isinstance(exc, urllib.error.HTTPError):
            response(exc)
        raise
    finally:
        try:
            event['duration_ms'] = round((time.monotonic() - start) * 1000)
            emit(event)
        except Exception:
            warn()


def summarize(path):
    groups, windows = {}, {}
    malformed = missing_quota = 0
    with open(path, encoding='utf-8') as stream:
        for line in stream:
            try:
                e = json.loads(line)
                key = (e['node'], e['component'], tuple(e['credentials']))
                c = groups.setdefault(key, Counter(attempted=0, completed=0, errors=0))
                c['attempted'] += 1
                c['completed'] += int(e.get('status') is not None)
                c['errors'] += int('error' in e or (e.get('status') or 0) >= 400)
                q = e.get('quota', {})
                try:
                    reset, remaining, used, limit = (int(q[k]) for k in ('reset', 'remaining', 'used', 'limit'))
                    resource = q['resource']
                    if not resource or 'unknown' in key[2]:
                        raise ValueError('unknown quota')
                    # Installation tokens are scoped to the runner repository.
                    # Other aliases are observations, not independent quota pools.
                    wk = (key[0], key[2], resource, reset)
                    windows.setdefault(wk, []).append((e.get('observed_ns', 0), remaining, used, limit))
                except (KeyError, TypeError, ValueError):
                    missing_quota += 1
            except (ValueError, KeyError, TypeError):
                malformed += 1
    quotas = []
    for (node, credentials, resource, reset), samples in windows.items():
        samples.sort()
        first, last = samples[0], samples[-1]
        quotas.append(dict(node=node, credentials=list(credentials), resource=resource,
                           reset=reset, samples=len(samples), limit=last[3],
                           remaining=last[1], used=last[2],
                           observed_used_delta=last[2]-first[2] if len(samples)>1 else None))
    return dict(malformed=malformed, missing_quota=missing_quota,
                requests_attempted=sum(c['attempted'] for c in groups.values()),
                requests_completed=sum(c['completed'] for c in groups.values()),
                errors=sum(c['errors'] for c in groups.values()),
                groups=[dict(node=k[0], component=k[1], credentials=list(k[2]), **v)
                        for k,v in groups.items()], quota_observations=quotas,
                coverage='instrumented_transport_only' if groups else 'no_observations',
                quota_note='observed deltas include concurrent activity; do not sum aliases')


if __name__ == '__main__':
    import sys
    path = os.getenv('FC_API_BUDGET_FILE')
    if not path or not os.path.isfile(path):
        print('FC_API_BUDGET_MISSING')
        sys.exit(1)
    print('FC_API_BUDGET_SUMMARY ' + json.dumps(summarize(path), sort_keys=True))
