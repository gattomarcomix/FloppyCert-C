#!/usr/bin/env python3
"""FC009: detect certified PLAN baselines and issue a binding realignment order.

The notification is a binding order: the LINE must realign on its next turn.
No merges are performed from this public runner.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request

SOURCE = "gattomarcomix/FloppyC"
HUB = "gattomarcomix/FloppyCert"
FLEET = [HUB] + [HUB + "-" + c for c in "ABC"]
DEST = os.getenv("FC_WORKER", HUB)

PLAN_TO_LINES = {"A": ["1", "2", "4"], "B": ["3", "5", "6"], "C": []}

SHA_RE = re.compile(r"^[0-9a-f]{40}$")
RUN_RE_R3 = re.compile(r"^R3 SHA ([0-9a-f]{40})$")


def observe_budget(method, token, response, component="fc009_hierarchical"):
    if os.getenv("GITHUB_ACTIONS") != "true":
        return
    alias = next((key for key in ("GITHUB_TOKEN", "FLOPPYC_REPO_TOKEN", "FLOPPYCHAT_TOKEN")
                  if token and token == os.getenv(key)), "other")
    headers = response.headers
    fields = ("Resource", "Limit", "Remaining", "Used", "Reset")
    budget = " ".join(f"{key}={headers.get('X-RateLimit-' + key, '?')}" for key in fields)
    print(f"T27_R2 {component} {alias} {method} {response.code} {budget}", file=sys.stderr)


def api(method, url, token, body=None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com" + url,
        data=data,
        method=method,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": "Bearer " + token,
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "FloppyCert-FC009-binding",
            **({"Content-Type": "application/json"} if data is not None else {}),
        },
    )
    try:
        from fc_api_budget import observe
        with observe("fc009_hierarchical", req, token) as record:
            with urllib.request.urlopen(req, timeout=30) as resp:
                record(resp)
                import io
                with io.TextIOWrapper(resp, encoding="utf-8") as stream:
                    return json.load(stream)
    except urllib.error.HTTPError as exc:
        remaining = exc.headers.get("X-RateLimit-Remaining", "unknown")
        reset = exc.headers.get("X-RateLimit-Reset", "unknown")
        retry = exc.headers.get("Retry-After", "unknown")
        raise RuntimeError(f"GitHub API {method} {url}: HTTP {exc.code}; "
                           f"rate_remaining={remaining} rate_reset={reset} retry_after={retry}") from exc


def pages(url, token, limit=None):
    page = 1
    while True:
        sep = "&" if "?" in url else "?"
        result = api("GET", f"{url}{sep}per_page=100&page={page}", token)
        items = result if isinstance(result, list) else result.get("workflow_runs", [])
        yield from items
        if len(items) < 100:
            break
        page += 1



def validate_designations(data):
    """Validate LINE-0's explicit, gate-qualified PLAN baseline registry."""
    if data == {}:
        return {}
    if not isinstance(data, dict) or data.get("schema") != "fc009-designations/v1":
        raise RuntimeError("FC009_INVALID_DESIGNATION_SCHEMA")
    plans = data.get("plans")
    if not isinstance(plans, dict):
        raise RuntimeError("FC009_INVALID_DESIGNATION_PLANS")
    assigned_lines = set()
    for name, item in plans.items():
        if not name.startswith("plan/001-") or not isinstance(item, dict):
            raise RuntimeError("FC009_INVALID_DESIGNATION_ENTRY")
        sha = item.get("sha")
        domain = item.get("domain_gate")
        lines = item.get("lines")
        if not isinstance(sha, str) or not SHA_RE.fullmatch(sha):
            raise RuntimeError("FC009_INVALID_DESIGNATION_SHA:" + name)
        if (not isinstance(domain, dict) or domain.get("status") != "PASS"
                or not isinstance(domain.get("evidence"), str) or not domain["evidence"].strip()):
            raise RuntimeError("FC009_DOMAIN_GATE_NOT_PROVEN:" + name)
        if (not isinstance(lines, list) or not lines
                or any(line not in {"1", "2", "3", "4", "5", "6", "7"} for line in lines)
                or len(set(lines)) != len(lines)):
            raise RuntimeError("FC009_INVALID_LINE_ASSIGNMENT:" + name)
        overlap = assigned_lines.intersection(lines)
        if overlap:
            raise RuntimeError("FC009_AMBIGUOUS_LINE_ASSIGNMENT:" + ",".join(sorted(overlap)))
        assigned_lines.update(lines)
    return plans


def gate_pass(runs, label, sha):
    """Require exact-SHA, completed PASS receipts; missing/active/failing is not PASS."""
    title = f"{label} SHA {sha}"
    matched = [run for run in runs if run.get("display_title") == title]
    return gate_state(matched, label, sha) == "PASS"


def gate_state(runs, label, sha):
    """Classify exact-SHA receipts independently of gate applicability."""
    if not SHA_RE.fullmatch(sha) or label not in ("R3", "SAN", "PERF"):
        raise ValueError("FC009_INVALID_GATE_IDENTITY")
    matched = [run for run in runs if run.get("display_title") == f"{label} SHA {sha}"]
    if any(run.get("status") == "completed" and run.get("conclusion") == "failure"
           for run in matched):
        return "FAIL"
    if matched and all(run.get("status") == "completed" and run.get("conclusion") == "success"
                       for run in matched):
        return "PASS"
    return "UNKNOWN"


def exact_gate_pass(label, sha, token):
    return exact_gate_state(label, sha, token) == "PASS"


def exact_gate_state(label, sha, token):
    runs = []
    workflow = "floppyc-san-gate-experimental.yml" if label == "SAN" else "floppyc-perf-gate-experimental.yml"
    for peer in FLEET:
        runs.extend(pages(f"/repos/{peer}/actions/workflows/{workflow}/runs", token, 2))
    return gate_state(runs, label, sha)


def publish_notifications(notifications, dest, token):
    if not notifications:
        print("FC009_STATUS=NO_QUALIFIED_BASELINE")
        return False
    if dest not in FLEET:
        raise RuntimeError("FC009_BLOCKED_UNKNOWN_DESTINATION")
    body = "\n\n".join(notifications)
    body += "\n\n---\nFCP v1.19 — hierarchical alignment is mandatory. This notice is a binding order. LINE owner realigns. No automatic merge."
    try:
        api("POST", f"/repos/{dest}/issues/1/comments", token, {"body": body})
    except Exception as exc:
        print(f"FC009_ISSUE_COMMENT_FAILED {type(exc).__name__}", file=sys.stderr)
        raise RuntimeError("FC009_ISSUE_COMMENT_FAILED") from exc
    print(f"FC009_ISSUE_COMMENT_POSTED repo={dest}")
    print("FC009_STATUS=BINDING_ORDER_ISSUED")
    return True


def load_designations():
    path = os.path.join(os.path.dirname(__file__), "fc009_designations.json")
    with open(path, "r", encoding="utf-8") as handle:
        return validate_designations(json.load(handle))


def load_required_gates():
    """Load the local shared policy; no exemption is authorized by schema v1."""
    path = os.path.join(os.path.dirname(__file__), "..", "config", "fc009_gate_policy.json")
    with open(path, encoding="utf-8") as handle:
        policy = json.load(handle)
    if (policy.get("schema_version") != 1
            or policy.get("default_required_gates") != ["R3", "SAN", "PERF"]
            or policy.get("plan_overrides") != {}
            or policy.get("known_candidate_failure_blocks_qualification") is not True):
        raise RuntimeError("FC009_INVALID_GATE_POLICY")
    return tuple(policy["default_required_gates"])


def qualification_ready(states, required_gates=("R3", "SAN", "PERF")):
    """Evaluate an explicitly authorized gate scope; default is conservative.

    The caller must establish any exemption from authoritative policy.
    A known failure on the candidate is never waived by an exemption.
    This is an acquisition decision, not a development HOLD decision.
    """
    gates = {"R3", "SAN", "PERF"}
    required = set(required_gates)
    if "R3" not in required or not required <= gates:
        raise ValueError("FC009_INVALID_REQUIRED_GATES")
    if set(states) != gates or any(value not in ("PASS", "FAIL", "UNKNOWN")
                                   for value in states.values()):
        raise ValueError("FC009_INVALID_GATE_STATES")
    return "FAIL" not in states.values() and all(states[gate] == "PASS" for gate in required)


def source_branches(source_token):
    from fc_r5_events import receive, rows
    data = receive(source_token)
    if data is not None:
        print("T27_R2 FC009 shared tips")
        return rows(data["tips"])
    return list(pages(f"/repos/{SOURCE}/branches", source_token, 10))


def resolve_qualified_registry(registry, source_token, *, reuse=False):
    """Resolve canonical qualified entries without silently overwriting conflicts."""
    if registry.get("schema_version") != 1 or not isinstance(registry.get("plans"), dict):
        raise RuntimeError("FC009_INVALID_CANONICAL_REGISTRY")
    qualified = {}
    aliases = {}
    if reuse:
        from fc_r5_events import receive
        data = receive(source_token)
        if data is not None:
            aliases = data["resolved"]
    for entry in registry["plans"].values():
        if entry.get("qualification") != "QUALIFIED":
            continue
        candidate = entry.get("qualified_sha")
        branch = entry.get("branch")
        if not isinstance(branch, str) or not branch.startswith("plan/001-"):
            raise RuntimeError("FC009_INVALID_CANONICAL_BRANCH")
        if branch in qualified:
            raise RuntimeError("FC009_DUPLICATE_CANONICAL_BRANCH")
        if not isinstance(candidate, str) or not re.fullmatch(r"[0-9a-f]{7,40}", candidate):
            raise RuntimeError("FC009_INVALID_CANONICAL_SHA")
        resolved = aliases.get(candidate) or api("GET", f"/repos/{SOURCE}/commits/{candidate}", source_token)["sha"]
        if not SHA_RE.fullmatch(resolved) or not resolved.startswith(candidate):
            raise RuntimeError("FC009_INVALID_CANONICAL_SHA")
        qualified[branch] = resolved
    return qualified


def incremental_main():
    if DEST not in FLEET:
        raise RuntimeError("FC009_BLOCKED_UNKNOWN_DESTINATION")
    source_token = os.environ.get("FLOPPYC_REPO_TOKEN", "")
    dest_token = os.environ.get("GITHUB_TOKEN", "")
    if not source_token or not dest_token:
        raise RuntimeError("BLOCKED_AUTH")

    success_shas = None

    def certified_shas():
        nonlocal success_shas
        if success_shas is None:
            r3_receipts = {}
            for peer in FLEET:
                for run in pages(f"/repos/{peer}/actions/workflows/floppyc-private-pilot.yml/runs", dest_token, 3):
                    match = RUN_RE_R3.fullmatch(run.get("display_title", ""))
                    if match:
                        r3_receipts.setdefault(match.group(1), []).append(run)
            success_shas = {sha for sha, runs in r3_receipts.items()
                            if gate_pass(runs, "R3", sha)}

            print(f"FC009_CERTIFIED_SHAS={len(success_shas)}")
        return success_shas

    branches = source_branches(source_token)
    plan_baselines = {}
    gate_history = {}

    def gate_runs(peer, gate):
        key = (peer, gate)
        if key not in gate_history:
            gate_history[key] = list(pages(f"/repos/{peer}/actions/workflows/floppyc-{gate.lower()}-gate-experimental.yml/runs", dest_token, 2))
        return gate_history[key]

    import base64
    registry_file = api("GET", f"/repos/{HUB}/contents/registry/qualified_baselines.json", dest_token)
    registry = json.loads(base64.b64decode(registry_file["content"]))
    qualified = resolve_qualified_registry(registry, source_token, reuse=True)

    for b in branches:
        name = b["name"]
        sha = b["commit"]["sha"]
        if not name.startswith("plan/001-"):
            continue
        if not SHA_RE.fullmatch(sha):
            continue
        if name.startswith("plan/001-a") or name.startswith("plan/001-b"):
            group = "A"
        elif name.startswith("plan/001-c") or name.startswith("plan/001-d"):
            group = "C"
        else:
            continue
        if qualified.get(name) != sha:
            continue
        if sha in certified_shas():
            states = {gate: gate_state(
                (run for peer in FLEET for run in gate_runs(peer, gate)), gate, sha)
                for gate in ("SAN", "PERF")}
            if not qualification_ready({"R3": "PASS", **states}, load_required_gates()):
                print(f"FC009_SKIP_UNQUALIFIED plan={name} sha={sha} gates={states}")
                continue
            plan_baselines.setdefault(group, []).append((name, sha))

    notifications = []
    # LINE 1: canonical incremental policy, independent of PLAN B HOLD.
    policy = registry.get("line_alignment_policy", {}).get("1", {})
    incremental = policy.get("mode") == "INCREMENTAL"
    if incremental:
        for key in policy["acquire_when_qualified"]:
            entry = registry["plans"][key]
            if entry.get("qualification") != "QUALIFIED":
                continue
            sha = qualified[entry["branch"]]
            if sha not in certified_shas():
                print(f"FC009_CANONICAL_R3_NOT_VISIBLE {key} {sha}")
                continue
            states = {gate: gate_state(
                (run for peer in FLEET for run in gate_runs(peer, gate)), gate, sha)
                for gate in ("SAN", "PERF")}
            if not qualification_ready({"R3": "PASS", **states}, load_required_gates()):
                print(f"FC009_CANONICAL_GATE_NOT_PROVEN {key} {sha} gates={states}")
                continue
            notifications.append(f"FC009 BINDING ORDER: LINE 1 acquire canonical PLAN {key} {sha} incrementally; PLAN B HOLD does not block A or CORE after A acquisition. Preserve history, merge, manifest, FC008. Integration promotion requires A+B and all gates.")
    for group, baselines in plan_baselines.items():
        lines = [n for n in PLAN_TO_LINES.get(group, []) if not (incremental and n == "1")]
        for plan_name, plan_sha in baselines:
            print(f"FC009_BASELINE group={group} plan={plan_name} sha={plan_sha}")
            line_list = ", ".join(f"line/{n}-*" for n in lines) if lines else "(none)"
            msg = (
                f"FC009 BINDING ORDER: {plan_name} certified baseline {plan_sha}.\n"
                f"LINE {line_list} MUST realign on its next turn.\n"
                f"Failure to realign before the next productive commit is a protocol violation."
            )
            print(f"FC009_NOTIFY {msg.replace(chr(10), ' | ')}")
            notifications.append(msg)

    if notifications and DEST in FLEET:
        body = "\n\n".join(notifications)
        body += "\n\n---\nFCP v1.19 — hierarchical alignment is mandatory. This notice is a binding order. LINE owner realigns. No automatic merge."
        try:
            api("POST", f"/repos/{DEST}/issues/1/comments", dest_token, {"body": body})
            print(f"FC009_ISSUE_COMMENT_POSTED repo={DEST}")
        except Exception as exc:
            print(f"FC009_ISSUE_COMMENT_FAILED {type(exc).__name__}", file=sys.stderr)
            raise

    print(f"FC009_NOTIFICATIONS={len(notifications)}")
    print("FC009_STATUS=BINDING_ORDER_ISSUED" if notifications and DEST in FLEET else "FC009_STATUS=NO_ORDER")


def designated_main():
    if DEST not in FLEET:
        raise RuntimeError("FC009_BLOCKED_UNKNOWN_DESTINATION")
    source_token = os.environ.get("FLOPPYC_REPO_TOKEN", "")
    dest_token = os.environ.get("GITHUB_TOKEN", "")
    if not source_token or not dest_token:
        raise RuntimeError("BLOCKED_AUTH")

    import base64
    registry_file = api("GET", f"/repos/{HUB}/contents/registry/qualified_baselines.json", dest_token)
    registry = json.loads(base64.b64decode(registry_file["content"]))
    canonical = resolve_qualified_registry(registry, source_token, reuse=True)
    designations = {name: item for name, item in load_designations().items()
                    if canonical.get(name) == item["sha"]}
    if not designations:
        print("FC009_QUALIFIED_BASELINES=0")
        print("FC009_NOTIFICATIONS=0")
        print("FC009_STATUS=NO_QUALIFIED_BASELINE")
        return

    r3_receipts = {}
    for peer in FLEET:
        for run in pages(f"/repos/{peer}/actions/workflows/floppyc-private-pilot.yml/runs", dest_token, 3):
            match = RUN_RE_R3.fullmatch(run.get("display_title", ""))
            if match:
                r3_receipts.setdefault(match.group(1), []).append(run)
    success_shas = {sha for sha, runs in r3_receipts.items()
                    if gate_pass(runs, "R3", sha)}

    print(f"FC009_CERTIFIED_SHAS={len(success_shas)}")

    branches = source_branches(source_token)
    plan_baselines = []
    gate_history = {}

    def cached_gate_state(gate, sha):
        if gate not in gate_history:
            workflow = ("floppyc-san-gate-experimental.yml" if gate == "SAN"
                        else "floppyc-perf-gate-experimental.yml")
            gate_history[gate] = [run for peer in FLEET
                                  for run in pages(f"/repos/{peer}/actions/workflows/{workflow}/runs",
                                                   dest_token, 2)]
        return gate_state(gate_history[gate], gate, sha)
    for b in branches:
        name = b["name"]
        sha = b["commit"]["sha"]
        if not name.startswith("plan/001-"):
            continue
        if not SHA_RE.fullmatch(sha):
            continue
        designation = designations.get(name)
        if not designation or designation.get("sha") != sha:
            continue
        if sha not in success_shas:
            print(f"FC009_SKIP_UNQUALIFIED plan={name} sha={sha} reason=R3_NOT_PASS")
            continue
        states = {"R3": "PASS", **{gate: cached_gate_state(gate, sha)
                                    for gate in ("SAN", "PERF")}}
        if not qualification_ready(states, load_required_gates()):
            print(f"FC009_SKIP_UNQUALIFIED plan={name} sha={sha} gates={states}")
            continue
        if sha in success_shas:
            plan_baselines.append((name, sha, designation["lines"]))


    notifications = []
    for plan_name, plan_sha, lines in plan_baselines:
            print(f"FC009_BASELINE plan={plan_name} sha={plan_sha}")
            line_list = ", ".join(f"line/{n}-*" for n in lines)
            msg = (
                f"FC009 BINDING ORDER: {plan_name} certified baseline {plan_sha}.\n"
                f"LINE {line_list} MUST realign on its next turn.\n"
                f"Failure to realign before the next productive commit is a protocol violation."
            )
            print(f"FC009_NOTIFY {msg.replace(chr(10), ' | ')}")
            notifications.append(msg)

    print(f"FC009_NOTIFICATIONS={len(notifications)}")
    publish_notifications(notifications, DEST, dest_token)


def load_node_mode(destination):
    if destination not in FLEET:
        raise RuntimeError("FC009_BLOCKED_UNKNOWN_DESTINATION")
    path = os.path.join(os.path.dirname(__file__), "..", "config", "fc009_node_profiles.json")
    with open(path, encoding="utf-8") as handle:
        policy = json.load(handle)
    profiles = policy.get("profiles")
    if policy.get("schema_version") != 1 or not isinstance(profiles, dict) or set(profiles) != set(FLEET):
        raise RuntimeError("FC009_INVALID_NODE_PROFILES")
    if any(not isinstance(item, dict) or item.get("mode") not in ("incremental", "designated")
           for item in profiles.values()):
        raise RuntimeError("FC009_INVALID_NODE_MODE")
    return profiles[destination]["mode"]


def fetch_authority_registry(commit, blob, token):
    """Fetch exact pinned registry bytes, never a moving branch reference."""
    from fc_blob_acquisition import decode_verified_blob
    if not SHA_RE.fullmatch(commit) or not SHA_RE.fullmatch(blob):
        raise ValueError("FC009_INVALID_AUTHORITY_REFERENCE")
    item = api("GET", f"/repos/{HUB}/contents/registry/qualified_baselines.json?ref={commit}", token)
    if item.get("type") != "file" or item.get("sha") != blob:
        raise ValueError("FC009_AUTHORITY_PATH_MISMATCH")
    data = item
    if item.get("encoding") != "base64" or "content" not in item or "size" not in item:
        data = api("GET", f"/repos/{HUB}/git/blobs/{blob}", token)
    try:
        return decode_verified_blob(data, blob)
    except ValueError as exc:
        if str(exc) == "BLOB_SIZE_MISMATCH":
            raise ValueError("FC009_INCOMPLETE_AUTHORITY_BLOB") from exc
        raise ValueError("FC009_INVALID_AUTHORITY_BLOB") from exc


def poll_authority_reference(token, previous_blob):
    """Discover registry changes using authenticated API and a pinned main HEAD."""
    if not SHA_RE.fullmatch(previous_blob):
        raise ValueError("FC009_INVALID_PREVIOUS_BLOB")
    ref = api("GET", f"/repos/{HUB}/git/ref/heads/main", token)
    commit = ref["object"]["sha"]
    if ref.get("ref") != "refs/heads/main" or ref["object"].get("type") != "commit" or not SHA_RE.fullmatch(commit):
        raise ValueError("FC009_INVALID_AUTHORITY_HEAD")
    item = api("GET", f"/repos/{HUB}/contents/registry/qualified_baselines.json?ref={commit}", token)
    blob = item["sha"]
    if item.get("type") != "file" or not SHA_RE.fullmatch(blob):
        raise ValueError("FC009_INVALID_AUTHORITY_PATH")
    return None if blob == previous_blob else (commit, blob)


def automatic_replica_sync():
    """Persist only historical evidence, using local repository blob CAS."""
    import base64
    import tempfile
    from pathlib import Path
    from fc009_snapshot import synchronize_local_bundle
    repository = os.environ["GITHUB_REPOSITORY"]
    if repository not in FLEET or os.environ.get("GITHUB_REF") != "refs/heads/main":
        raise ValueError("FC009_SYNC_BRANCH_GUARD")
    token = os.environ["GITHUB_TOKEN"]
    path = "registry/fc009_verified_bundle.json"
    endpoint = f"/repos/{repository}/contents/{path}"
    item = api("GET", endpoint + "?ref=main", token)
    if item.get("type") != "file" or not SHA_RE.fullmatch(item["sha"]):
        raise ValueError("FC009_INVALID_LOCAL_BUNDLE")
    raw = base64.b64decode("".join(item["content"].split()), validate=True)
    old = json.loads(raw)["snapshot"]
    commit, blob = old["authority_commit"], old["authority_blob"]
    # Release anchor independently verified at the Hub registry path.
    # Only historical evidence. load_local_snapshot checks the exact Git bytes.
    anchor = ("b7e962bdb6c0c6bcfbdc0e110c4bb0d69a6721bf",
              "3962eabd5f9e0b57d93f6484faeafef6c5a23395", 3)
    if (commit, blob) == anchor[:2]:
        previous = anchor
    else:
        authoritative = fetch_authority_registry(commit, blob, token)
        previous = (commit, blob, json.loads(authoritative)["generation"])
    with tempfile.TemporaryDirectory() as root:
        local = Path(root) / path
        local.parent.mkdir()
        local.write_bytes(raw)
        from fc009_snapshot import load_local_snapshot
        load_local_snapshot(root, *previous)
        # A moving ref can only confirm identical bytes. Pin any update anew.
        live = api("GET", f"/repos/{HUB}/contents/registry/qualified_baselines.json?ref=main", token)
        if live.get("type") == "file" and live.get("sha") == blob and live.get("encoding") == "base64":
            from fc_blob_acquisition import decode_verified_blob
            decode_verified_blob(live, blob)
            print("FC009_STATUS=HISTORICAL_REPLICA_UNCHANGED")
            return
        changed = poll_authority_reference(token, blob)
        if changed is None:
            print("FC009_STATUS=HISTORICAL_REPLICA_UNCHANGED")
            return
        result = synchronize_local_bundle(root,
            lambda c, b: fetch_authority_registry(c, b, token),
            previous, (*changed, previous[2]))
        if result["status"] == "ADVANCE":
            api("PUT", endpoint, token, {
                "message": "FC009: refresh historical replica [skip ci]",
                "branch": "main", "sha": item["sha"],
                "content": base64.b64encode(local.read_bytes()).decode("ascii")})
        print(json.dumps(result))


def synchronize_main():
    from fc009_snapshot import synchronize_local_bundle
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    def trust(prefix):
        return (os.environ[prefix + "_COMMIT"], os.environ[prefix + "_BLOB"],
                int(os.environ[prefix + "_GENERATION"]))
    previous = trust("FC009_PREVIOUS_AUTHORITY")
    token = os.environ["GITHUB_TOKEN"]
    if os.environ.get("FC009_SYNC_DISCOVER") == "1":
        from fc009_snapshot import load_local_snapshot
        load_local_snapshot(root, *previous)
        changed = poll_authority_reference(token, previous[1])
        if changed is None:
            print("FC009_STATUS=HISTORICAL_REPLICA_UNCHANGED")
            return
        incoming = (*changed, previous[2])
    else:
        incoming = trust("FC009_INCOMING_AUTHORITY")
    result = synchronize_local_bundle(root,
        lambda commit, blob: fetch_authority_registry(commit, blob, token),
        previous, incoming)
    print(json.dumps(result))
    print("FC009_STATUS=HISTORICAL_REPLICA_SYNC")


def independent_main():
    from fc009_snapshot import load_local_snapshot, load_registry_for_mode
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    commit = os.environ.get("FC009_TRUSTED_AUTHORITY_COMMIT", "")
    blob = os.environ.get("FC009_TRUSTED_AUTHORITY_BLOB", "")
    minimum = int(os.environ["FC009_MINIMUM_GENERATION"])
    result = load_registry_for_mode("independent", None,
        lambda: load_local_snapshot(root, commit, blob, minimum))
    print(json.dumps({"mode": "independent", "historical_only": True,
                      "binding_orders_allowed": False, "registry": result["registry"]}))
    print("FC009_STATUS=LOCAL_EVIDENCE_ONLY")


def main():
    mode = load_node_mode(DEST)
    operation = os.environ.get("FC009_OPERATION_MODE", "coordinated")
    if operation == "automatic-sync":
        automatic_replica_sync()
        return
    if operation == "synchronize":
        synchronize_main()
        return
    if operation == "independent":
        independent_main()
        return
    if operation != "coordinated":
        raise RuntimeError("FC009_INVALID_OPERATION_MODE")
    if mode == "incremental":
        incremental_main()
    else:
        designated_main()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"FC009_FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
