"""Public Actions dispatch authority. No private payload or worker credentials on disk."""
import base64
import hashlib
import json
import os
import re
import secrets
import urllib.request
import urllib.error
from email.utils import parsedate_to_datetime

HUB = "gattomarcomix/FloppyCert"
FLEET = tuple(HUB + s for s in ("", "-A", "-B", "-C"))
ANCHOR = "b8c0d400aa8190ac8376ee0c135246c5113b7b62"
REF = "r5-poller"
TTL = 900


def initial():
    return dict(anchor=ANCHOR, epoch=0, owner=None, run=None, until=0,
                nonce=None, pending=None, receipts={})


class Hold(RuntimeError):
    pass


def validate(s):
    if (type(s) is not dict or s.keys() != initial().keys() or s["anchor"] != ANCHOR
            or type(s["epoch"]) is not int or type(s["until"]) is not int
            or type(s["receipts"]) is not dict):
        raise Hold("invalid ledger")
    if s == initial():
        return
    if (s["epoch"] < 1 or s["owner"] not in FLEET or s["until"] <= 0
            or not re.fullmatch(r"[1-9][0-9]*:[1-9][0-9]*", s["run"])
            or not re.fullmatch("[a-f0-9]{32}", s["nonce"])
            or any(not re.fullmatch("[a-f0-9]{64}", k) or v not in
                   ("accepted", "uncertain") for k, v in s["receipts"].items())
            or (s["pending"] is not None and
                s["receipts"].get(s["pending"]) != "uncertain")):
        raise Hold("malformed authority")


class AlreadyAccepted(Hold):
    pass


class GitHub:
    def __init__(self, token, ref=REF):
        if not token or ref not in (REF, "r5-poller-proof"):
            raise Hold("missing authority or invalid ref")
        self.token, self.ref = token, ref

    def request(self, path, body=None):
        req = urllib.request.Request("https://api.github.com/repos/" + path,
            method="GET" if body is None else "PUT",
            data=None if body is None else json.dumps(body).encode(),
            headers={"Authorization": "Bearer " + self.token,
                     "Content-Type": "application/json", "Cache-Control": "no-cache"})
        from fc_api_budget import observe
        with observe("fc_r5_leader", req, self.token) as record:
            with urllib.request.urlopen(req, timeout=20) as r:
                record(r)
                return json.load(r), int(parsedate_to_datetime(r.headers["Date"]).timestamp())

    def read(self):
        item, now = self.request(HUB + "/contents/authority.json?ref=" + self.ref)
        raw = base64.b64decode(item["content"])
        if hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest() != item["sha"]:
            raise Hold("invalid blob")
        return item["sha"], json.loads(raw), now

    def cas(self, old, s):
        raw = json.dumps(s, sort_keys=True, separators=(",", ":")).encode()
        if len(raw) > 950000:
            raise Hold("ledger capacity")
        reply, _ = self.request(HUB + "/contents/authority.json", {
            "branch": self.ref, "message": "R5 poller epoch %d" % s["epoch"],
            "sha": old, "content": base64.b64encode(raw).decode()})
        if reply["content"]["sha"] != hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest():
            raise Hold("unverified commit")

    def stopped(self, owner, run):
        rid, attempt = run.split(":")
        data, _ = self.request(owner + "/actions/runs/" + rid + "/attempts/" + attempt)
        return (data.get("id") == int(rid) and data.get("run_attempt") == int(attempt)
                and data.get("repository", {}).get("full_name") == owner
                and data.get("status") == "completed")


class Leader:
    def __init__(self, db, node, run):
        self.db, self.node, self.run = db, node, run
        self.epoch = None

    def load(self):
        rev, s, now = self.db.read()
        validate(s)
        return rev, s, now

    def save(self, rev, s):
        s["nonce"] = secrets.token_hex(16)
        validate(s)
        self.db.cas(rev, s)

    def tick(self):
        rev, s, now = self.load()
        expired = now >= s["until"]
        if not expired and s["owner"] != self.node:
            return False
        same = (s["owner"], s["run"]) == (self.node, self.run)
        if self.epoch is not None and (expired or not same or self.epoch != s["epoch"]):
            return False
        if s["pending"] or (not expired and not same):
            if not self.db.stopped(s["owner"], s["run"]):
                return False
            # A dead runner may have submitted its request. Never repeat that key.
            s["pending"] = None
        if not same or expired:
            s["epoch"] += 1
        s.update(owner=self.node, run=self.run, until=now + TTL)
        try:
            self.save(rev, s)
        except urllib.error.HTTPError as exc:
            if exc.code != 409:
                raise
            # A competing writer won the CAS. Never acquire authority
            # from an uncommitted local state; defer to the next tick.
            return False
        self.epoch = s["epoch"]
        return True

    def notify_once(self, key, send):
        try:
            self.dispatch(key, send)
        except AlreadyAccepted:
            return False
        return True

    def dispatch(self, key, send):
        digest = hashlib.sha256(key.encode()).hexdigest()
        rev, s, now = self.load()
        if ((s["owner"], s["run"], s["epoch"]) != (self.node, self.run, self.epoch)
                or now >= s["until"] or s["pending"] is not None):
            raise Hold("fenced or busy")
        if s["receipts"].get(digest) == "accepted":
            raise AlreadyAccepted(digest)
        if digest in s["receipts"]:
            raise Hold("already submitted or unresolved " + digest)
        s["pending"] = digest
        s["receipts"][digest] = "uncertain"
        self.save(rev, s)
        # No takeover while this run can still issue its reserved POST.
        rev, current, now = self.load()
        if current != s or now >= current["until"]:
            raise Hold("reservation lost")
        result = send()
        current["pending"] = None
        current["receipts"][digest] = "accepted"
        self.save(rev, current)
        return result


def acquire(token, worker):
    if (worker != os.environ["GITHUB_REPOSITORY"] or worker not in FLEET
            or os.environ["GITHUB_REF"] != "refs/heads/main"
            or os.environ["GITHUB_WORKFLOW_REF"] != worker +
            "/.github/workflows/floppycert-federated-poller.yml@refs/heads/main"):
        raise Hold("unauthorized entry")
    leader = Leader(GitHub(token), worker,
                    os.environ["GITHUB_RUN_ID"] + ":" + os.environ["GITHUB_RUN_ATTEMPT"])
    return leader if leader.tick() else None
