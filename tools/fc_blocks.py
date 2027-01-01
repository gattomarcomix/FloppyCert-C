#!/usr/bin/env python3
"""Canonical blocks registry reader and updater.

All pollers and coordination tools read active blocks from FloppyCert.
Updates are performed only by the hub process.
"""
import json
import os
import urllib.request
from datetime import datetime, timezone

HUB = "gattomarcomix/FloppyCert"
BLOCKS_PATH = "registry/blocks.json"


def load_blocks(token=None):
    """Load the canonical blocks registry. Prefer local file when running on the hub."""
    local = os.path.join(os.path.dirname(__file__), "..", BLOCKS_PATH)
    if os.path.isfile(local):
        with open(local, "r", encoding="utf-8") as f:
            return json.load(f)

    if not token:
        raise RuntimeError("BLOCKS_REGISTRY_ERROR: no local registry and no token")

    url = f"https://api.github.com/repos/{HUB}/contents/{BLOCKS_PATH}"
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github.raw",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "FloppyCert-fc-blocks",
        },
    )
    try:
        from fc_api_budget import observe
        with observe("fc_blocks", req, token) as record:
            with urllib.request.urlopen(req, timeout=30) as resp:
                record(resp)
                return json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        raise RuntimeError(f"BLOCKS_REGISTRY_ERROR: {type(exc).__name__}") from exc


def active_blocks(registry, line=None, plan=None):
    """Return active blocks, optionally filtered by affected line or plan."""
    blocks = registry.get("blocks", [])
    result = [b for b in blocks if b.get("status") == "ACTIVE"]
    if line:
        result = [b for b in result if line in b.get("affected_lines", [])]
    if plan:
        result = [b for b in result if plan in b.get("affected_plans", [])]
    return result


def is_operation_blocked(registry, line, operation):
    """Return True if the given operation is blocked for the line."""
    for b in active_blocks(registry, line=line):
        if operation in b.get("blocked_operations", []):
            return True
    return False


def update_block(registry, block_id, **fields):
    """Update an existing block in-memory."""
    for b in registry.get("blocks", []):
        if b.get("block_id") == block_id:
            b.update(fields)
            registry["generation"] = registry.get("generation", 0) + 1
            registry["updated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            return registry
    raise KeyError(f"block {block_id} not found")


def add_block(registry, block):
    """Add a new block."""
    registry.setdefault("blocks", []).append(block)
    registry["generation"] = registry.get("generation", 0) + 1
    registry["updated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return registry


def save_blocks_local(registry):
    """Write the blocks registry to the local path (hub only)."""
    local = os.path.join(os.path.dirname(__file__), "..", BLOCKS_PATH)
    os.makedirs(os.path.dirname(local), exist_ok=True)
    with open(local, "w", encoding="utf-8") as f:
        json.dump(registry, f, indent=2)
        f.write("\n")
    return local


def auto_resolve_policy_blocks(blocks_registry, baselines_registry):
    """Automatically resolve administrative blocks whose release condition is satisfied by the canonical baselines registry.

    Currently handles LINE1-FC009-CONTRADICTION when line_alignment_policy.1.mode == INCREMENTAL.
    Returns True if any block was updated.
    """
    updated = False
    policy = baselines_registry.get("line_alignment_policy", {}).get("1", {})
    if policy.get("mode") == "INCREMENTAL":
        for b in blocks_registry.get("blocks", []):
            if b.get("block_id") == "LINE1-FC009-CONTRADICTION" and b.get("status") == "ACTIVE":
                b["status"] = "RESOLVED"
                b["resolved_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                b["description"] = (b.get("description", "") +
                                    " Auto-resolved: incremental policy active.")
                blocks_registry["generation"] = blocks_registry.get("generation", 0) + 1
                blocks_registry["updated_at"] = b["resolved_at"]
                updated = True
                print("BLOCKS_AUTO_RESOLVED LINE1-FC009-CONTRADICTION")
    return updated


def ihr_enabled(registry):
    """Return True if the IHR mechanism is marked enabled in the blocks registry."""
    return registry.get("ihr", {}).get("enabled", False)


def may_develop_under_ihr(registry, line, alignment_state):
    """Return True if DEVELOP is allowed under the current IHR alignment state.

    ALIGNMENT_IN_PROGRESS and FULLY_RECONCILED allow DEVELOP on acquired units.
    UNRECONCILED still respects ordinary blocks.
    """
    if not ihr_enabled(registry):
        return not is_operation_blocked(registry, line, "DEVELOP")
    if alignment_state in ("ALIGNMENT_IN_PROGRESS", "FULLY_RECONCILED"):
        return True
    return not is_operation_blocked(registry, line, "DEVELOP")
