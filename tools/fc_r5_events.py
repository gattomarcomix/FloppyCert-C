"""R5 acquisition journal. Only metadata, authenticated and encrypted at rest."""
import base64
import hashlib
import json
import os
import re
import tempfile
import urllib.error
from pathlib import Path

from fc_r5_leader import HUB, GitHub

PATH = HUB + '/contents/source-events-v1.bin'
RECOVERY = 1800
SHA = re.compile('[a-f0-9]{40}')


def cipher(secret, domain):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    if not secret:
        raise ValueError('missing R5 key material')
    return AESGCM(HKDF(algorithm=hashes.SHA256(), length=32, salt=b'FloppyCert-R5-v1',
                       info=domain).derive(secret.encode()))


def seal(key, data):
    nonce = os.urandom(12)
    return nonce + key.encrypt(nonce, json.dumps(data, separators=(',', ':')).encode(), PATH.encode())


def unseal(key, raw):
    return json.loads(key.decrypt(raw[:12], raw[12:], PATH.encode()))


class Journal:
    def __init__(self, token):
        self.db = GitHub(token)
        self.key = cipher(token, b'event-journal')
        self.url = PATH + '?ref=' + self.db.ref
        self.sha = None

    def load(self):
        try:
            item, now = self.db.request(self.url)
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                raise
            self.sha = None
            return dict(tips={}, pending={}, checks={}, resolved={}, dirty=True, at=0), 0
        self.sha = item['sha']
        raw = base64.b64decode(item['content'])
        if hashlib.sha1(b'blob %d\0' % len(raw) + raw).hexdigest() != self.sha:
            raise ValueError('invalid journal blob')
        from cryptography.exceptions import InvalidTag
        try:
            return unseal(self.key, raw), now
        except InvalidTag:
            raise RuntimeError('R5 journal authentication failed, reconcile key rotation') from None

    def save(self, data):
        raw = seal(self.key, data)
        if len(raw) > 950000:
            raise RuntimeError('R5 event capacity')
        body = dict(branch=self.db.ref, message='R5 source acquisition checkpoint',
                    content=base64.b64encode(raw).decode())
        if self.sha:
            body['sha'] = self.sha
        result, now = self.db.request(PATH, body)
        self.sha = result['content']['sha']
        if hashlib.sha1(b'blob %d\0' % len(raw) + raw).hexdigest() != self.sha:
            raise RuntimeError('unverified R5 event checkpoint')
        return now


def acquire_events(store, trigger, leader, discover, resolve):
    for attempt in range(4):
        data, now = store.load()
        if not trigger and not data['dirty'] and 0 <= now-data['at'] < RECOVERY:
            return data
        if not trigger and not leader:
            if not data['at']:
                print('R5 waiting for source bootstrap')
            return data
        try:
            if not data['dirty'] or not store.sha or trigger:
                data['dirty'] = True
                now = store.save(data)
            tips = {}
            try:
                batch = list(discover())
            except (OSError, RuntimeError):
                if not data['at']:
                    raise
                print('::warning::R5 source unavailable, retry checkpoint retained')
                return data
            for b in batch:
                name, sha = b['name'], b['commit']['sha']
                if name in tips or not SHA.fullmatch(sha):
                    raise ValueError('invalid source page')
                tips[name] = sha
            if not tips and data['tips']:
                raise ValueError('unexpected empty source snapshot')
            for name, sha in tips.items():
                if data['tips'].get(name) != sha:
                    data['pending'].setdefault(sha, name)
            data.update(tips=tips, at=now, dirty=False, resolved={})
            print('T27_R2 R5 source refresh', 'trigger' if trigger else 'recovery')
            store.save(data)
            # Failure of optional alias resolution cannot discard acquired tips.
            try:
                data['resolved'] = resolve()
                if data['resolved']:
                    store.save(data)
            except Exception:
                print('R5_ALIAS_CACHE_DEFERRED')
            return data
        except urllib.error.HTTPError as exc:
            if exc.code not in (409, 422) or attempt == 3:
                raise


def handoff(data, secret):
    if not os.getenv('RUNNER_TEMP'):
        return
    root = Path(os.environ['RUNNER_TEMP'])
    with tempfile.NamedTemporaryFile(dir=root, delete=False) as out:
        out.write(seal(cipher(secret, b'fc009'), data))
    os.replace(out.name, root / 'r5-fc009.bin')


def receive(secret):
    if not os.getenv('RUNNER_TEMP'):
        return None
    path = Path(os.environ['RUNNER_TEMP']) / 'r5-fc009.bin'
    if not path.exists():
        return None
    data = unseal(cipher(secret, b'fc009'), path.read_bytes())
    if data is None or data['dirty']:
        raise RuntimeError('FC009_SOURCE_REFRESH_PENDING')
    return data


def rows(tips):
    return [dict(name=name, commit=dict(sha=sha)) for name, sha in tips.items()]
