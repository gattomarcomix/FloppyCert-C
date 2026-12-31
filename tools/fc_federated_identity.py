"""Pure federation identity checks; repository names are not credentials.

Use the existing canonical hub constant. No environment reads, dispatch,
registry writes or authority grants occur here.
"""
import json
import re
from pathlib import Path
from fc_registry import HUB

def parse_fleet(raw):
    """The canonical hub stays first. Membership alone never grants a lease."""
    nodes = json.loads(raw)
    owner = HUB.split("/")[0]
    if (type(nodes) is not list or not nodes or nodes[0] != HUB
            or any(type(node) is not str or not re.fullmatch(
                re.escape(owner) + r"/[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", node)
                   for node in nodes)
            or len(set(node.casefold() for node in nodes)) != len(nodes)):
        raise ValueError("INVALID_FLEET")
    return tuple(nodes)


FLEET = parse_fleet((Path(__file__).resolve().parents[1] /
                     "config/fc_fleet.json").read_text(encoding="utf-8"))


def resolve_worker(checkout_repository, requested_worker=None):
    """Bind a requested worker to the independently trusted checkout identity.

    Missing checkout evidence fails closed, even with an explicit worker.
    The caller must authenticate checkout_repository independently.
    """
    if type(checkout_repository) is not str or checkout_repository not in FLEET:
        return None
    if requested_worker is not None:
        if type(requested_worker) is not str or requested_worker != checkout_repository:
            return None
    return checkout_repository


def is_federated_worker(repository):
    """Membership only; does not imply authorization for any object."""
    return type(repository) is str and repository in FLEET
