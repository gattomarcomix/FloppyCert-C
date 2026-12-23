#!/usr/bin/env python3
"""Incremental Hierarchical Reconciliation (IHR).

General mechanism: any issuer may notify any recipients of a reconciled atomic unit.
Baseline remains the unit of certification and promotion.
"""
import hashlib
import json
import os
import re
from datetime import datetime, timezone

SHA_RE = re.compile(r"^[0-9a-f]{40}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_ready(issuer, recipients, source_commit, files, seq=None):
    """Create a RECONCILIATION_READY event.

    files: list of {"path": str, "content": bytes or str} or {"path": str, "sha256": str}
    """
    if not SHA_RE.fullmatch(source_commit):
        raise ValueError("invalid source_commit")
    if not recipients:
        raise ValueError("recipients required")

    normalized = []
    for f in files:
        path = f["path"]
        if "sha256" in f:
            sha = f["sha256"]
            if not SHA256_RE.fullmatch(sha):
                raise ValueError(f"invalid sha256 for {path}")
        else:
            content = f.get("content", b"")
            if isinstance(content, str):
                content = content.encode("utf-8")
            sha = hashlib.sha256(content).hexdigest()
        normalized.append({"path": path, "sha256": sha})

    event_id = seq if seq else f"IHR-{issuer}-{utc_now().replace('-','').replace(':','').replace('T','').replace('Z','')}"
    return {
        "event": "RECONCILIATION_READY",
        "id": event_id,
        "issuer": issuer,
        "recipients": list(recipients),
        "source_commit": source_commit,
        "files": normalized,
        "status": "RECONCILED",
        "baseline_promoted": False,
        "certification": "PENDING",
        "timestamp": utc_now(),
    }


def make_ack(ready_event, recipient, acquired_files):
    """Create a RECONCILIATION_ACK for a previously received READY."""
    if ready_event.get("event") != "RECONCILIATION_READY":
        raise ValueError("not a READY event")
    if recipient not in ready_event.get("recipients", []):
        raise ValueError("recipient not in READY list")
    expected = {f["path"] for f in ready_event["files"]}
    if set(acquired_files) != expected:
        raise ValueError("acquired_files must match the READY unit exactly")
    return {
        "event": "RECONCILIATION_ACK",
        "id": ready_event["id"],
        "recipient": recipient,
        "source_commit": ready_event["source_commit"],
        "acquired_files": list(acquired_files),
        "status": "ACQUIRED",
        "timestamp": utc_now(),
    }


def validate_ready(event):
    """Return True if the event is a well-formed RECONCILIATION_READY."""
    required = {"event", "id", "issuer", "recipients", "source_commit", "files", "status", "baseline_promoted", "certification"}
    if not required.issubset(event.keys()):
        return False
    if event["event"] != "RECONCILIATION_READY":
        return False
    if not SHA_RE.fullmatch(event["source_commit"]):
        return False
    if not event["recipients"] or not event["files"]:
        return False
    for f in event["files"]:
        if "path" not in f or not SHA256_RE.fullmatch(f.get("sha256", "")):
            return False
    return True


def validate_ack(event, ready_event=None):
    """Return True if the event is a well-formed RECONCILIATION_ACK."""
    required = {"event", "id", "recipient", "source_commit", "acquired_files", "status"}
    if not required.issubset(event.keys()):
        return False
    if event["event"] != "RECONCILIATION_ACK" or event["status"] != "ACQUIRED":
        return False
    if ready_event and event["id"] != ready_event["id"]:
        return False
    return True


def is_unit_acquired(acks, ready_event, recipient):
    """Return True if the recipient has acknowledged the full unit."""
    for ack in acks:
        if (ack.get("event") == "RECONCILIATION_ACK"
                and ack.get("id") == ready_event["id"]
                and ack.get("recipient") == recipient
                and set(ack.get("acquired_files", [])) == {f["path"] for f in ready_event["files"]}):
            return True
    return False


def alignment_state(ready_events, acks, recipient):
    """Return ALIGNMENT_IN_PROGRESS, FULLY_RECONCILED, or UNRECONCILED for a recipient."""
    if not ready_events:
        return "UNRECONCILED"
    acquired = sum(1 for r in ready_events if is_unit_acquired(acks, r, recipient))
    if acquired == len(ready_events):
        return "FULLY_RECONCILED"
    if acquired > 0:
        return "ALIGNMENT_IN_PROGRESS"
    return "UNRECONCILED"
