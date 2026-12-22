#!/usr/bin/env python3
"""Canonical qualified baselines registry reader.

All pollers must read this from FloppyCert (the single source of truth).
No independent local copies of dynamic SHA state.
"""
import json
import os
import urllib.request

HUB = "gattomarcomix/FloppyCert"
REGISTRY_PATH = "registry/qualified_baselines.json"


def load_registry(token=None):
    """Load the canonical registry. Prefer local file when running on the hub;
    otherwise fetch from the hub repository via API.
    """
    local = os.path.join(os.path.dirname(__file__), "..", REGISTRY_PATH)
    if os.path.isfile(local):
        with open(local, "r", encoding="utf-8") as f:
            return json.load(f)

    if not token:
        raise RuntimeError("REGISTRY_ERROR: no local registry and no token to fetch")

    url = f"https://api.github.com/repos/{HUB}/contents/{REGISTRY_PATH}"
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github.raw",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "FloppyCert-fc-registry",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        raise RuntimeError(f"REGISTRY_ERROR: {type(exc).__name__}") from exc


def qualified_sha_for_plan(registry, plan_key):
    """Return the qualified SHA for a plan key (e.g. '001.A'), or None."""
    plans = registry.get("plans", {})
    entry = plans.get(plan_key)
    if not entry:
        return None
    sha = entry.get("qualified_sha")
    if isinstance(sha, str) and len(sha) >= 7:
        return sha
    return None
