"""Shared FC008/FC011 admission primitives; no network or dispatch side effects."""
import re

GATES = frozenset(("R3", "SAN", "PERF"))
ACTIVE = frozenset(("PENDING", "RUNNING", "DISPATCHED_UNCONFIRMED", "SUSPENDED"))
SHA = re.compile(r"[0-9a-f]{40}")

def certification_keys(request):
    """Validate an explicit CERT manifest and return exact candidate/gate keys."""
    if request.get("service") != "CERT":
        raise ValueError("not a CERT request")
    sha = request.get("sha")
    gates = request.get("gates")
    if not isinstance(sha, str) or not SHA.fullmatch(sha):
        raise ValueError("invalid candidate SHA")
    if not isinstance(gates, list) or len(gates) != 3 or set(gates) != GATES:
        raise ValueError("invalid gate set")
    return frozenset((sha, gate) for gate in gates)

def reserved_keys(requests):
    """Return reservations for dispatched, nonterminal CERT requests."""
    keys = set()
    for request in requests:
        if request.get("service") != "CERT" or request.get("state") not in ACTIVE:
            continue
        if not request.get("dispatched_at"):
            continue
        current = certification_keys(request)
        if keys.intersection(current):
            raise ValueError("ambiguous active certification reservation")
        keys.update(current)
    return frozenset(keys)
