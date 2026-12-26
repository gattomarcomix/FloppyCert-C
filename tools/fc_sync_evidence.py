"""Content evidence for reconciliation; never grants publication authority."""
from fc_blob_identity import git_blob_sha
from fc_sync_decision import decide_sync


def decide_verified_content(contract, previous, candidate, previous_raw,
                            candidate_raw, previous_blob, candidate_blob, *,
                            authority_verified=False, freshness_verified=False):
    """Bind content comparison to independently authenticated blob identities.

    Missing or mismatched content fails closed. Exclusive advances remain
    blocked until a publication-bound fencing mechanism exists.
    This initial adapter accepts in-memory bytes, not a streaming source.
    """
    from fc_object_contract import validate_object_contract
    policy = validate_object_contract(contract)
    if not isinstance(previous_raw, bytes) or not isinstance(candidate_raw, bytes):
        return "HOLD"
    if (git_blob_sha(previous_raw) != previous_blob
            or git_blob_sha(candidate_raw) != candidate_blob):
        return "HOLD"
    return decide_sync(policy, previous, candidate,
                       previous_raw == candidate_raw,
                       authority_verified=authority_verified,
                       identity_verified=True,
                       freshness_verified=freshness_verified,
                       prefix_preserved=candidate_raw.startswith(previous_raw),
                       exclusive_writer_verified=False)


def decide_verified_stream(contract, previous, candidate, previous_stream,
                           candidate_stream, previous_size, candidate_size,
                           previous_blob, candidate_blob, *,
                           authority_verified=False, freshness_verified=False):
    """Compare blocking binary streams from their current positions.

    Read each stream once, with bounded buffers; verify both complete Git
    blob identities and lengths before passing any evidence to the engine.
    Streams remain caller-owned. No publication or fencing is performed.
    """
    import hashlib
    from fc_object_contract import validate_object_contract
    policy = validate_object_contract(contract)
    if any(type(size) is not int or size < 0
           for size in (previous_size, candidate_size)):
        return "HOLD"
    if previous_stream is candidate_stream:
        return "HOLD"

    def digest(size):
        return hashlib.sha1(b"blob " + str(size).encode("ascii") + b"\0")

    def read_exact(stream, count):
        data = bytearray()
        while len(data) < count:
            chunk = stream.read(count - len(data))
            if not isinstance(chunk, bytes) or not chunk or len(chunk) > count - len(data):
                raise ValueError("SYNC_STREAM_LENGTH")
            data.extend(chunk)
        return bytes(data)

    old_hash, new_hash = digest(previous_size), digest(candidate_size)
    prefix = previous_size <= candidate_size
    same = previous_size == candidate_size
    old_left, new_left = previous_size, candidate_size
    try:
        while old_left or new_left:
            a = read_exact(previous_stream, min(old_left, 65536))
            b = read_exact(candidate_stream, min(new_left, 65536))
            old_hash.update(a)
            new_hash.update(b)
            old_left -= len(a)
            new_left -= len(b)
            prefix = prefix and b.startswith(a)
            same = same and a == b
        if previous_stream.read(1) != b"" or candidate_stream.read(1) != b"":
            return "HOLD"
    except (OSError, ValueError, TypeError, AttributeError):
        return "HOLD"
    if old_hash.hexdigest() != previous_blob or new_hash.hexdigest() != candidate_blob:
        return "HOLD"
    return decide_sync(policy, previous, candidate, same,
                       authority_verified=authority_verified,
                       identity_verified=True,
                       freshness_verified=freshness_verified,
                       prefix_preserved=prefix,
                       exclusive_writer_verified=False)
