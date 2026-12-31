"""R5 canonical registry access: remote read and fenced blob CAS."""
import base64
import hashlib
import json

PATHS = frozenset(("registry/qualified_baselines.json", "registry/blocks.json"))
HUB = "gattomarcomix/FloppyCert"


def read_registry(api, token, path):
    if path not in PATHS:
        raise ValueError("invalid registry path")
    item = api("GET", f"/repos/{HUB}/contents/{path}?ref=main", token)
    raw = base64.b64decode(item["content"])
    sha = hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()
    if sha != item["sha"]:
        raise RuntimeError("registry blob mismatch")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise RuntimeError("invalid registry")
    return sha, data


def write_registry(api, token, leader, path, old_sha, data):
    if path not in PATHS or leader is None:
        raise ValueError("registry authority required")
    raw = (json.dumps(data, indent=2, sort_keys=True) + "\n").encode()
    new_sha = hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()
    key = json.dumps(["registry", path, old_sha, new_sha])
    def send():
        reply = api("PUT", f"/repos/{HUB}/contents/{path}", token, {
            "branch": "main", "sha": old_sha,
            "message": "R5 fenced registry update",
            "content": base64.b64encode(raw).decode()})
        if reply["content"]["sha"] != new_sha:
            raise RuntimeError("registry postimage mismatch")
        return reply
    return leader.dispatch(key, send)
