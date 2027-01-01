#!/usr/bin/env python3
"""FC011: CAS queue and evidence reconciliation."""
import json
import os
import sys
import time
import urllib.request
import urllib.error

REGISTRY = "registry/fc011_requests.json"
RECEIPTS = "registry/fc011_receipts"

def api(method, path, token, payload=None):
    url = "https://api.github.com" + path
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Accept": "application/vnd.github+json",
        "Authorization": "Bearer " + token,
        "User-Agent": "FloppyCert-FC011",
        "Content-Type": "application/json",
    })
    try:
        from fc_api_budget import observe
        with observe("fc011_remote_exec", req, token) as record:
            with urllib.request.urlopen(req, timeout=60) as resp:
                record(resp)
                body = resp.read()
                if resp.status == 204 or not body:
                    return {"_status": resp.status}
                return json.loads(body.decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode() if e.fp else ""
        return {"_error": True, "_status": e.code, "_body": body}


import base64
import re
from collections import Counter
from fc_cert_admission import certification_keys

GATES = {"R3": "floppyc-private-pilot.yml", "SAN": "floppyc-san-gate-experimental.yml",
         "PERF": "floppyc-perf-gate-experimental.yml"}
DEV = "fc011-devtest.yml"
SOURCE = "gattomarcomix/FloppyC"
from pathlib import Path
from fc011_profiles import load_profile, PROFILE_CONFIG

SELECTOR_CONFIG = "config/fc011_selectors.json"

def load_selectors():
    data = json.loads((Path(__file__).resolve().parent.parent / SELECTOR_CONFIG).read_text(encoding="utf-8"))
    values = data["dev_test_selectors"]
    if not isinstance(values, list) or any(not isinstance(v, str) for v in values) or len(values) != len(set(values)):
        raise RuntimeError("FC011 invalid selector configuration")
    catalog = data.get("selector_catalog")
    if not isinstance(catalog, dict) or set(catalog) != set(values):
        raise RuntimeError("FC011 selector catalog mismatch")
    for selector, entry in catalog.items():
        if not isinstance(entry, dict) or entry.get("lifecycle") not in ("stable", "temporary"):
            raise RuntimeError("FC011 invalid selector lifecycle")
        if entry.get("status") != "active" or any(
                not isinstance(entry.get(k), str) or not entry[k].strip()
                for k in ("owner", "purpose")):
            raise RuntimeError("FC011 invalid active selector metadata")
        expected = {"workflow": ".github/workflows/fc011-devtest.yml",
                    "selector": selector, "source_identity": "exact_sha",
                    "scope": "declared_selector_only"}
        if entry.get("contract") != expected:
            raise RuntimeError("FC011 invalid selector execution contract")
    source_policy = data["dev_source_policy"]
    if source_policy not in ("historical_commit", "branch_head"):
        raise RuntimeError("FC011 invalid DEV source policy")
    return set(values), source_policy

def load_effective_selectors():
    local = load_selectors()
    repository = os.environ.get("GITHUB_REPOSITORY")
    if repository is None:
        if __name__ == "__main__":
            raise RuntimeError("FC011 missing repository identity")
        return local  # Offline legacy test imports only.
    federated = load_profile(repository)
    if federated != local:
        raise RuntimeError("FC011 federated/local profile mismatch")
    return federated

DEV_TEST_SELECTORS, DEV_SOURCE_POLICY = load_effective_selectors()


def checked(response):
    if response.get("_error"):
        raise RuntimeError("API status %s" % response.get("_status"))
    return response


def remote(path):
    item = api("GET", root + "/contents/" + path + "?ref=main", token)
    if item.get("_status") == 404:
        return None, None
    checked(item)
    return json.loads(base64.b64decode(item["content"])), item["sha"]


def write(path, data, version):
    head = checked(api("GET", root + "/branches/main", token))
    if head["name"] != "main" or head["commit"]["sha"] != os.environ["GITHUB_SHA"]:
        # Receipt and queue commits advance HEAD. Only allow identical worker code.
        if head["name"] != "main":
            raise RuntimeError("BG001")
        for file in ("tools/fc011_remote_exec.py", ".github/workflows/fc011-devtest.yml", SELECTOR_CONFIG,
                     "tools/fc_cert_admission.py", "tools/fc011_profiles.py", PROFILE_CONFIG,
                     "tools/fc011_devtest_admission.sh", "tools/fc011_devtest_contract.py", "tools/fc011_devtest_queue.py", "tools/fc011_devtest_standard.sh",
                     "tools/fc011_devtest_a.sh", "tools/fc011_devtest_winapi.sh",
                     "tools/fc011_devtest_2192.sh", "tools/fc011_devtest_c_basic.sh",
                     "tools/fc011_devtest_d024.sh", "tools/fc011_source_policy.py", "tools/fc011_manifest_acquisition.py", "tools/fc011_attestation.py", "tools/fc011_source_authorization.py", "tools/fc011_approval_provider.py", "config/fc011_approval_index.json"):
            item = checked(api("GET", root + "/contents/" + file + "?ref=" + head["commit"]["sha"], token))
            with open(file, "rb") as f:
                if base64.b64decode(item["content"]) != f.read():
                    raise RuntimeError("stale worker")
    body = dict(branch="main", message="FC011 " + path,
                content=base64.b64encode((json.dumps(data, indent=2)+"\n").encode()).decode())
    if version:
        body["sha"] = version
    result = checked(api("PUT", root + "/contents/" + path, token, body))
    if remote(path) != (data, result["content"]["sha"]):
        raise RuntimeError("readback conflict")
    return result["content"]["sha"]


def publish(receipt):
    path = RECEIPTS + "/" + receipt["request_id"] + ".json"
    old, version = remote(path)
    if old is None:
        write(path, receipt, None)
    elif old != receipt:
        raise RuntimeError("receipt conflict")


def runs(wf, titles, since, created_filter=None):
    found = {}
    for page in range(1, 11):
        url = root + "/actions/workflows/%s/runs?branch=main&per_page=100&page=%d" % (wf, page)
        if created_filter:
            url += "&created=" + urllib.parse.quote(created_filter, safe="")
        rows = checked(api("GET", url, token))["workflow_runs"]
        for row in rows:
            if (row["display_title"] in titles and row["created_at"] >= since
                    and row["event"] in ("workflow_dispatch", "repository_dispatch")
                    and row["head_branch"] == "main"):
                found[row["id"]] = row
        if len(rows) < 100 or rows[-1]["created_at"] < since:
            return list(found.values())
    raise RuntimeError("incomplete run history")


def evidence(r):
    sha, rid = r["sha"], r["id"]
    dev = r["service"] == "DEV_TEST"
    result = []
    for gate in (["DEV_TEST"] if dev else r["gates"]):
        titles = ["DEV_TEST %s SHA %s" % (rid, sha)] if dev else [gate + " SHA " + sha]
        if gate == "PERF":
            titles.append("Paired PERF request " + sha)
        matches = runs(DEV if dev else GATES[gate], titles, r["dispatched_at"])
        if len(matches) > 1:
            raise RuntimeError("ambiguous run")
        if not matches:
            continue
        row = matches[0]
        worker_workflow_sha = ""
        if dev:
            path = ".github/workflows/" + DEV
            item = checked(api("GET", root + "/contents/" + path + "?ref=" + row["head_sha"], token))
            worker_workflow_sha = item["sha"]
            pinned = r.get("worker_workflow_sha")
            if pinned and pinned != worker_workflow_sha:
                raise RuntimeError("FC011_WORKFLOW_REVISION_MISMATCH")
            if not pinned:
                with open(path, "rb") as f:
                    if base64.b64decode(item["content"]) != f.read():
                        raise RuntimeError("unverified DEV_TEST revision")
            r["worker_workflow_sha"] = worker_workflow_sha
        result.append(dict(gate=gate, run_id=row["id"], url=row["html_url"],
                           attempt=row["run_attempt"], status=row["status"],
                           conclusion=row["conclusion"], revision=row["head_sha"],
                           worker_workflow_sha=worker_workflow_sha))
    return result


def reconcile(r):
    rows = evidence(r)
    if not rows:
        r["classification"] = "DISPATCHED_UNCONFIRMED"
        return
    r.update(state="RUNNING", run_id=rows[0]["run_id"], evidence=rows, classification="AWAITING_RESULTS")
    if len(rows) != (1 if r["service"] == "DEV_TEST" else len(r["gates"])):
        return
    if any(x["status"] != "completed" or not x["conclusion"] for x in rows):
        return
    outcomes = {x["conclusion"] for x in rows}
    state = ("PASS" if outcomes == {"success"} else "FAIL" if "failure" in outcomes
             else "CANCELLED" if "cancelled" in outcomes else "INFRA_FAIL")
    receipt = {k: r[k] for k in ("service", "sha", "requester", "run_id", "evidence")}
    receipt.update(request_id=r["id"], state=state, test=r.get("test"), branch=r.get("branch"))
    publish(receipt)
    r.update(state=state, classification="RECEIPT_VERIFIED")


def dispatch(r):
    if r["service"] == "CERT":
        if os.getenv("FC008_OWNER_APPROVED") != "true":
            raise RuntimeError("FC011 owner approval required")
        accepted = {}
        for gate in r["gates"]:
            inputs = {"source_sha": r["sha"]}
            if gate == "PERF" and r.get("parent_sha"):
                inputs["parent_sha"] = r["parent_sha"]
            response = api("POST", root + "/actions/workflows/" + GATES[gate] + "/dispatches",
                           token, {"ref": "main", "inputs": inputs})
            accepted[gate] = response.get("_status", 0)
        complete = all(status == 204 for status in accepted.values())
        return {"_status": 204 if complete else 202, "gate_dispatches": accepted}
    return api("POST", root + "/actions/workflows/" + DEV + "/dispatches", token,
               {"ref": "main", "inputs": {"request_id": r["id"], "source_sha": r["sha"],
                                          "test": r.get("test", "")}})


def existing_cert_runs(request):
    """Conservative local-history check; never infer certification from a title."""
    commit = checked(api("GET", "/repos/" + SOURCE + "/commits/" + request["sha"],
                         os.environ["FLOPPYC_REPO_TOKEN"]))
    if commit.get("sha") != request["sha"]:
        raise RuntimeError("source SHA mismatch")
    since = commit["commit"]["committer"]["date"]
    found = {}
    for gate in request["gates"]:
        titles = [gate + " SHA " + request["sha"]]
        if gate == "PERF":
            titles.append("Paired PERF request " + request["sha"])
        matches = runs(GATES[gate], titles, since, ">=" + since)
        if matches:
            found[gate] = [dict(run_id=row["id"], attempt=row["run_attempt"],
                                url=row["html_url"], status=row["status"],
                                conclusion=row["conclusion"], revision=row["head_sha"],
                                title=row["display_title"],
                                evidence_state="UNVERIFIED")
                           for row in sorted(matches, key=lambda x: x["id"])]
    return found


def valid_cert_manifest(request):
    try:
        certification_keys(request)
    except (ValueError, TypeError):
        return False
    return True


def process():
    data, version = remote(REGISTRY)
    queue = data["requests"]
    ids = Counter(r["id"] for r in queue)
    if any(n != 1 or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", i)
           for i, n in ids.items()):
        raise RuntimeError("duplicate or invalid id")
    for r in queue:
        if r["state"] not in ("PENDING", "RUNNING", "DISPATCHED_UNCONFIRMED", "SUSPENDED"):
            continue
        before = dict(r)
        cert = r["service"] == "CERT"
        sha = r.get("sha", "")
        if not re.fullmatch("[0-9a-f]{40}", sha or ""):
            r["hold_reason"] = "missing_or_invalid_sha"
        elif r.get("request_id", r["id"]) != r["id"] or not r.get("requester"):
            r["hold_reason"] = "invalid_identity"
        elif cert and (not valid_cert_manifest(r)
                       or sum(x.get("sha") == sha and x["service"] == "CERT"
                              for x in queue) != 1):
            r["hold_reason"] = "missing_gates_or_ambiguous_cert"
        elif not cert and (r["service"] != "DEV_TEST" or r.get("test", "") not in DEV_TEST_SELECTORS):
            r["hold_reason"] = "unsupported_test"
        elif r.get("dispatched_at"):
            r.pop("hold_reason", None)
            reconcile(r)
        elif cert and os.getenv("FC008_OWNER_APPROVED") != "true":
            r["hold_reason"] = "owner_poll_required"
        elif r.get("run_id") or r["state"] in ("RUNNING", "DISPATCHED_UNCONFIRMED"):
            r["hold_reason"] = "missing_dispatch_time"
        elif not r.get("branch") or r.get("repository") != SOURCE:
            r["hold_reason"] = "missing_source_manifest"
        else:
            branch = urllib.parse.quote(r["branch"], safe="")
            if not cert and DEV_SOURCE_POLICY == "historical_commit":
                src = checked(api("GET", "/repos/"+SOURCE+"/commits/"+sha, os.environ["FLOPPYC_REPO_TOKEN"]))
                valid_source = src.get("sha") == sha
            else:
                src = checked(api("GET", "/repos/"+SOURCE+"/branches/"+branch, os.environ["FLOPPYC_REPO_TOKEN"]))
                valid_source = src["name"] == r["branch"] and src["commit"]["sha"] == sha
            if not valid_source:
                r["hold_reason"] = "source_head_mismatch"
            else:
                if cert:
                    existing = existing_cert_runs(r)
                    if existing:
                        r.update(hold_reason="existing_cert_runs_require_acquisition", existing_gate_runs=existing)
                        if before != r:
                            version = write(REGISTRY, data, version)
                        continue
                r.pop("hold_reason", None)
                r.update(state="PENDING", classification="DISPATCHED_UNCONFIRMED",
                         dispatched_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
                version = write(REGISTRY, data, version)
                response = dispatch(r)
                status = response.get("_status", 0)
                if status in (400, 401, 403, 404, 422):
                    r.pop("dispatched_at")
                    r.update(classification="REJECTED", last_error=status,
                             last_error_body=(response.get("_body", "") or "")[:1000])
                elif status == 204:
                    r["classification"] = "DISPATCH_ACCEPTED"
                    if cert:
                        r["gate_dispatches"] = response.get("gate_dispatches", {})
                elif status == 202 and cert:
                    r["classification"] = "DISPATCH_PARTIAL"
                    r["gate_dispatches"] = response.get("gate_dispatches", {})
                else:
                    continue
        if before != r:
            version = write(REGISTRY, data, version)


if __name__ == "__main__":
    import urllib.parse
    repo = os.environ["GITHUB_REPOSITORY"]
    if (sys.argv[1:] != ["process"] or os.environ["GITHUB_REF"] != "refs/heads/main"
            or repo not in {"gattomarcomix/FloppyCert" + suffix for suffix in ("", "-A", "-B", "-C")}):
        sys.exit("BG001")
    root = "/repos/" + repo
    token = os.environ["GITHUB_TOKEN"]
    process()
