"""Pure generation record validation; no persistence or authority grant."""
from fc_writer_fence import IDENTIFIER
from fc_remote_cas import SHA
from fc_generation import compare_generation


def validate_generation_record(record, object_id):
    """Bind a nonnegative generation to one object and exact Git blob."""
    if (type(record) is not dict or set(record) != {
            "schema_version", "object_id", "generation", "blob"}):
        raise ValueError("FCE_INVALID_GENERATION_RECORD")
    if type(record["schema_version"]) is not int or record["schema_version"] != 1:
        raise ValueError("FCE_INVALID_GENERATION_SCHEMA")
    if (type(object_id) is not str or not IDENTIFIER.fullmatch(object_id)
            or type(record["object_id"]) is not str
            or record["object_id"] != object_id):
        raise ValueError("FCE_INVALID_GENERATION_OBJECT")
    if type(record["generation"]) is not int or record["generation"] < 0:
        raise ValueError("FCE_INVALID_GENERATION")
    if type(record["blob"]) is not str or not SHA.fullmatch(record["blob"]):
        raise ValueError("FCE_INVALID_GENERATION_BLOB")
    return dict(record)


def compare_generation_records(previous, candidate, object_id):
    """Classify verified records, including same-content generation advances.

    Caller must verify both blob identities and pin the previous record to
    the authoritative head. ADVANCE is not permission to publish.
    """
    old = validate_generation_record(previous, object_id)
    new = validate_generation_record(candidate, object_id)
    return compare_generation(old["generation"], new["generation"],
                              old["blob"] == new["blob"])


def read_pinned_generation(expected_head, generation_path, object_path,
                           object_id, read, read_blob):
    """Acquire a generation record and verify its content reference at one head.

    Paths must originate from trusted configuration. No write or grant occurs.
    Return (record, record_blob) or None; missing records are not bootstrap.
    """
    import json
    from fc_federated_identity import HUB
    from fc_remote_cas import observe_remote_file
    from fc_blob_identity import git_blob_sha

    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("FCE_DUPLICATE_GENERATION_FIELD")
            result[key] = value
        return result

    try:
        if type(expected_head) is not str or not SHA.fullmatch(expected_head):
            return None
        if type(generation_path) is not str or type(object_path) is not str:
            return None
        if (generation_path == object_path
                or generation_path.startswith(object_path + "/")
                or object_path.startswith(generation_path + "/")):
            return None
        head, record_blob = observe_remote_file(HUB, "main", generation_path, read)
        if head != expected_head or record_blob is None:
            return None
        raw = read_blob(HUB, record_blob)
        if type(raw) is not bytes or git_blob_sha(raw) != record_blob:
            return None
        record = validate_generation_record(
            json.loads(raw, object_pairs_hook=unique_pairs), object_id)
        head, blob = observe_remote_file(HUB, "main", object_path, read)
        if head != expected_head or blob != record["blob"]:
            return None
        return record, record_blob
    except (ValueError, TypeError, KeyError, OSError, RuntimeError):
        return None
