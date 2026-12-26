"""FCE object contract: declarative policy, not authorization or execution."""
import re

STRATEGIES = frozenset(("AUTHORITATIVE", "MERGEABLE", "APPEND_ONLY", "EXCLUSIVE"))
VISIBILITIES = frozenset(("PRIVATE", "PUBLIC"))
FIELDS = frozenset(("schema_version", "object_id", "strategy", "authority",
                    "visibility", "freshness_seconds"))


def validate_object_contract(contract):
    """Validate a policy obtained from an independently trusted source.

    An authority is a logical policy identifier, not a physical node or a
    credential. This validator never grants access or executes reconciliation.
    """
    if not isinstance(contract, dict) or set(contract) != FIELDS:
        raise ValueError("FCE_INVALID_OBJECT_CONTRACT")
    if type(contract["schema_version"]) is not int or contract["schema_version"] != 1:
        raise ValueError("FCE_INVALID_CONTRACT_SCHEMA")
    for field in ("object_id", "authority"):
        value = contract[field]
        if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", value):
            raise ValueError("FCE_INVALID_" + field.upper())
    if not isinstance(contract["strategy"], str) or contract["strategy"] not in STRATEGIES:
        raise ValueError("FCE_INVALID_STRATEGY")
    if not isinstance(contract["visibility"], str) or contract["visibility"] not in VISIBILITIES:
        raise ValueError("FCE_INVALID_VISIBILITY")
    freshness = contract["freshness_seconds"]
    if type(freshness) is not int or freshness <= 0:
        raise ValueError("FCE_INVALID_FRESHNESS")
    return dict(contract)
