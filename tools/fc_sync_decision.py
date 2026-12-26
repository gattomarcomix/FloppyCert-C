"""Pure FCE reconciliation decisions; no authorization or execution."""
from fc_object_contract import validate_object_contract
from fc_generation import compare_generation


def decide_authoritative(contract, previous, candidate, same_content, *,
                         authority_verified=False, identity_verified=False,
                         freshness_verified=False):
    """Decide for authenticated evidence supplied by a trusted caller.

    Verification flags are caller attestations, not credentials.
    No persistence or network operation is performed.
    """
    policy = validate_object_contract(contract)
    if policy["strategy"] != "AUTHORITATIVE":
        return "HOLD"
    if not all(flag is True for flag in (
            authority_verified, identity_verified, freshness_verified)):
        return "HOLD"
    if previous is None or candidate is None or same_content is None:
        return "HOLD"
    return compare_generation(previous, candidate, same_content)


def decide_mergeable(contract, previous, candidate, same_content, *,
                     authority_verified=False, identity_verified=False,
                     freshness_verified=False):
    """Classify authenticated versions without performing a semantic merge.

    A newer divergent version requires reconciliation; generation alone
    does not establish that local changes are included in the candidate.
    Equal-generation divergence remains a conflict.
    """
    policy = validate_object_contract(contract)
    if policy["strategy"] != "MERGEABLE":
        return "HOLD"
    if not all(flag is True for flag in (
            authority_verified, identity_verified, freshness_verified)):
        return "HOLD"
    if previous is None or candidate is None or same_content is None:
        return "HOLD"
    decision = compare_generation(previous, candidate, same_content)
    if decision == "ADVANCE" and not same_content:
        return "MERGE_REQUIRED"
    return decision


def decide_append_only(contract, previous, candidate, same_content, *,
                       authority_verified=False, identity_verified=False,
                       freshness_verified=False, prefix_preserved=None):
    """Classify append-only updates using caller-verified prefix evidence."""
    policy = validate_object_contract(contract)
    if policy["strategy"] != "APPEND_ONLY":
        return "HOLD"
    if not all(flag is True for flag in (
            authority_verified, identity_verified, freshness_verified)):
        return "HOLD"
    if previous is None or candidate is None or same_content is None:
        return "HOLD"
    decision = compare_generation(previous, candidate, same_content)
    if decision != "ADVANCE" or same_content:
        return decision
    if prefix_preserved is True:
        return "ADVANCE"
    if prefix_preserved is False:
        return "CONFLICT"
    return "HOLD"


def decide_exclusive(contract, previous, candidate, same_content, *,
                     authority_verified=False, identity_verified=False,
                     freshness_verified=False, exclusive_writer_verified=False):
    """Classify updates under caller-verified exclusive writer ownership.

    The caller must retain and revalidate ownership through publication;
    this pure decision does not acquire a lock or fence a stale writer.
    """
    policy = validate_object_contract(contract)
    if policy["strategy"] != "EXCLUSIVE":
        return "HOLD"
    if not all(flag is True for flag in (
            authority_verified, identity_verified, freshness_verified)):
        return "HOLD"
    if previous is None or candidate is None or same_content is None:
        return "HOLD"
    decision = compare_generation(previous, candidate, same_content)
    if decision == "ADVANCE" and exclusive_writer_verified is not True:
        return "HOLD"
    return decision


def decide_sync(contract, previous, candidate, same_content, *,
                authority_verified=False, identity_verified=False,
                freshness_verified=False, prefix_preserved=None,
                exclusive_writer_verified=False):
    """Dispatch only according to the independently trusted object contract.

    Strategy-specific evidence cannot substitute for common attestations.
    This entry point performs no merge, locking, authorization or publication.
    """
    policy = validate_object_contract(contract)
    common = dict(authority_verified=authority_verified,
                  identity_verified=identity_verified,
                  freshness_verified=freshness_verified)
    strategy = policy["strategy"]
    args = (policy, previous, candidate, same_content)
    if strategy == "AUTHORITATIVE":
        return decide_authoritative(*args, **common)
    if strategy == "MERGEABLE":
        return decide_mergeable(*args, **common)
    if strategy == "APPEND_ONLY":
        return decide_append_only(*args, prefix_preserved=prefix_preserved,
                                  **common)
    if strategy == "EXCLUSIVE":
        return decide_exclusive(*args,
                                exclusive_writer_verified=exclusive_writer_verified,
                                **common)
    return "HOLD"
