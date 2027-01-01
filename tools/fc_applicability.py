#!/usr/bin/env python3
"""Gate applicability: blocks follow the code that contains the regression.

A certification failure blocks a chat only if:
- the failure belongs to a certification the chat itself requested, or
- the chat has received (via Git ancestry or IHR) the modifications responsible for the failure.

Otherwise development continues.
"""
import json
import urllib.error
import urllib.request

SOURCE = "gattomarcomix/FloppyC"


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
            "User-Agent": "FloppyCert-applicability",
            **({"Content-Type": "application/json"} if data is not None else {}),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            if url.startswith("/repos/" + SOURCE + "/"):
                from fc009_hierarchical import observe_budget
                observe_budget(method, token, resp, "fc_applicability")
            raw = resp.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        if url.startswith("/repos/" + SOURCE + "/"):
            from fc009_hierarchical import observe_budget
            observe_budget(method, token, exc, "fc_applicability")
        raise RuntimeError(f"GitHub API {method} {url}: HTTP {exc.code}") from exc


_checks = None


def use_checks(checks):
    global _checks
    _checks = checks


def is_ancestor(token, candidate_sha, line_sha):
    """Return True if candidate_sha is an ancestor of (or equal to) line_sha."""
    if candidate_sha == line_sha:
        return True
    import re
    key = candidate_sha + line_sha
    cacheable = _checks is not None and all(re.fullmatch("[a-f0-9]{40}", x) for x in (candidate_sha, line_sha))
    if cacheable and key in _checks:
        return _checks[key]
    cmp = api("GET", f"/repos/{SOURCE}/compare/{candidate_sha}...{line_sha}", token)
    status = cmp.get("status")
    if status not in ("ahead", "identical", "behind", "diverged"):
        raise ValueError("FC_APPLICABILITY_UNKNOWN_COMPARE_STATUS")
    result = status in ("ahead", "identical")
    if cacheable:
        _checks[key] = result
    return result


def ihr_received(acks, ready_events, line, candidate_sha):
    """Return True if the line has acknowledged any IHR unit that originated from candidate_sha."""
    for ready in ready_events:
        if ready.get("source_commit") != candidate_sha:
            continue
        if ready.get("event") != "RECONCILIATION_READY":
            continue
        for ack in acks:
            if (ack.get("event") == "RECONCILIATION_ACK"
                    and ack.get("id") == ready.get("id")
                    and ack.get("recipient") == line):
                return True
    return False


def applicability(token, line_sha, candidate_sha, acks=None, ready_events=None, line=None):
    """Determine whether a failure on candidate_sha applies to line_sha.

    Returns one of:
      OWN          — the line itself owns the failing certification
      RECEIVED     — the responsible modifications were received (ancestry or IHR)
      NOT_RECEIVED — the modifications were not received
      UNKNOWN      — could not determine (API error or incomplete data)
    """
    if line_sha == candidate_sha:
        return "OWN"

    # Positive IHR evidence remains valid even when genealogy is unavailable.
    if acks and ready_events and line and ihr_received(acks, ready_events, line, candidate_sha):
        return "RECEIVED"

    # Genealogy check
    try:
        if is_ancestor(token, candidate_sha, line_sha):
            return "RECEIVED"
    except Exception:
        return "UNKNOWN"

    # IHR receipts
    if acks and ready_events and line:
        if ihr_received(acks, ready_events, line, candidate_sha):
            return "RECEIVED"

    return "NOT_RECEIVED"


def should_block(applicability_result):
    """Return True if the applicability result requires a HOLD."""
    return applicability_result in ("OWN", "RECEIVED")


def format_applicability_notice(owner, sha, gate, result, affected_lines, reason):
    """Produce a structured notification that includes applicability."""
    return "\n".join([
        f"{gate}_FAIL",
        f"owner: {owner}",
        f"sha: {sha}",
        f"applicability: {result}",
        f"affected_lines: {', '.join(affected_lines) or 'none'}",
        f"reason: {reason}",
        "promotion: BLOCKED" if should_block(result) else "promotion: NOT_BLOCKED_FOR_THIS_LINE",
        "FCP — blocks follow the code, not the hierarchy.",
    ])
