"""Pure federation identity checks; repository names are not credentials.

Use the existing canonical hub constant. No environment reads, dispatch,
registry writes or authority grants occur here.
"""
from fc_registry import HUB

FLEET = (HUB,) + tuple(HUB + "-" + suffix for suffix in "ABC")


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
