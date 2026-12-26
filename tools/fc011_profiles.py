"""FC011 federated selector catalog validation (no dispatch side effects)."""
import json
from pathlib import Path

PROFILE_CONFIG = "config/fc011_node_profiles.json"
NODES = {"gattomarcomix/FloppyCert" + suffix for suffix in ("", "-A", "-B", "-C")}

def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("FC011 duplicate configuration key: " + key)
        result[key] = value
    return result

def load_profile(repository, root=None):
    if repository not in NODES:
        raise ValueError("FC011 unknown node")
    root = Path(root) if root is not None else Path(__file__).resolve().parent.parent
    data = json.loads((root / PROFILE_CONFIG).read_text(encoding="utf-8"),
                      object_pairs_hook=_unique_object)
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise ValueError("FC011 unsupported schema")
    catalog = data["selector_catalog"]
    profiles = data["profiles"]
    if not isinstance(catalog, dict) or not isinstance(profiles, dict) or set(profiles) != NODES:
        raise ValueError("FC011 invalid catalog or node set")
    for selector, entry in catalog.items():
        expected = {"workflow": ".github/workflows/fc011-devtest.yml",
                    "selector": selector, "source_identity": "exact_sha",
                    "scope": "declared_selector_only"}
        if (not isinstance(entry, dict)
                or entry.get("lifecycle") not in ("stable", "temporary")
                or entry.get("status") != "active"
                or entry.get("contract") != expected
                or any(not isinstance(entry.get(k), str) or not entry[k].strip()
                       for k in ("owner", "purpose"))):
            raise ValueError("FC011 invalid selector metadata: " + selector)
    for node, profile in profiles.items():
        values = profile["dev_test_selectors"]
        if (not isinstance(values, list)
                or any(not isinstance(v, str) or v not in catalog for v in values)
                or len(values) != len(set(values))
                or profile["dev_source_policy"] not in ("branch_head", "historical_commit")):
            raise ValueError("FC011 invalid node profile: " + node)
    profile = profiles[repository]
    return set(profile["dev_test_selectors"]), profile["dev_source_policy"]


def load_catalog(root=None):
    """Return validated universal selectors, independent of node identity."""
    root = Path(root) if root is not None else Path(__file__).resolve().parent.parent
    data = json.loads((root / PROFILE_CONFIG).read_text(encoding="utf-8"),
                      object_pairs_hook=_unique_object)
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise ValueError("FC011 unsupported schema")
    catalog = data["selector_catalog"]
    if not isinstance(catalog, dict) or not catalog:
        raise ValueError("FC011 invalid catalog")
    for selector, entry in catalog.items():
        expected = {"workflow": ".github/workflows/fc011-devtest.yml",
                    "selector": selector, "source_identity": "exact_sha",
                    "scope": "declared_selector_only"}
        if (not isinstance(entry, dict)
                or entry.get("lifecycle") not in ("stable", "temporary")
                or entry.get("status") != "active"
                or entry.get("contract") != expected
                or any(not isinstance(entry.get(k), str) or not entry[k].strip()
                       for k in ("owner", "purpose"))):
            raise ValueError("FC011 invalid selector metadata: " + selector)
    return frozenset(catalog)
