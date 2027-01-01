"""Shared verification of immutable Git REST blob responses."""
import base64
import re
from fc_blob_identity import git_blob_sha


def decode_verified_blob(item, expected):
    """Return exact bytes only after metadata, size and object identity checks."""
    if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{40}", expected):
        raise ValueError("BLOB_INVALID_IDENTITY")
    if not isinstance(item, dict) or item.get("sha") != expected or item.get("encoding") != "base64":
        raise ValueError("BLOB_INVALID_METADATA")
    encoded = item.get("content")
    if not isinstance(encoded, str):
        raise ValueError("BLOB_INVALID_CONTENT")
    raw = base64.b64decode("".join(encoded.split()), validate=True)
    if type(item.get("size")) is not int or item["size"] != len(raw):
        raise ValueError("BLOB_SIZE_MISMATCH")
    if git_blob_sha(raw) != expected:
        raise ValueError("BLOB_IDENTITY_MISMATCH")
    return raw


def decode_base64_chunks(chunks):
    """Decode text chunks strictly, retaining at most three residual characters."""
    pending = ""
    finished = False
    for chunk in chunks:
        if not isinstance(chunk, str):
            raise ValueError("BLOB_INVALID_CONTENT")
        clean = "".join(chunk.split())
        if not clean:
            continue
        if finished:
            raise ValueError("BLOB_TRAILING_BASE64")
        data = pending + clean
        end = len(data) - len(data) % 4
        complete, pending = data[:end], data[end:]
        if not complete:
            continue
        if "=" in complete:
            if pending or "=" in complete[:-4]:
                raise ValueError("BLOB_TRAILING_BASE64")
            finished = True
        decoded = base64.b64decode(complete, validate=True)
        if decoded:
            yield decoded
    if pending:
        raise ValueError("BLOB_INCOMPLETE_BASE64")


def acquire_verified_stream(chunks, expected, size):
    """Return a seekable temporary binary file only after full verification.

    The caller owns the returned file and must close it. No destination is
    published here. Input chunks must be bounded by the transport.
    """
    return acquire_verified_bytes(decode_base64_chunks(chunks), expected, size)


def acquire_verified_bytes(chunks, expected, size):
    """Stage raw byte chunks and return only after exact identity verification."""
    import tempfile
    from fc_blob_identity import git_blob_sha_chunks

    if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{40}", expected):
        raise ValueError("BLOB_INVALID_IDENTITY")
    if type(size) is not int or size < 0:
        raise ValueError("BLOB_INVALID_SIZE")
    staged = tempfile.TemporaryFile(mode="w+b")
    try:
        def staged_chunks():
            received = 0
            for raw in chunks:
                if not isinstance(raw, bytes):
                    raise TypeError("Git blob chunks require bytes")
                received += len(raw)
                if received > size:
                    raise ValueError("BLOB_SIZE_MISMATCH")
                if staged.write(raw) != len(raw):
                    raise OSError("BLOB_SHORT_WRITE")
                yield raw

        if git_blob_sha_chunks(staged_chunks(), size) != expected:
            raise ValueError("BLOB_IDENTITY_MISMATCH")
        staged.flush()
        staged.seek(0)
        return staged
    except BaseException:
        staged.close()
        raise


def acquire_raw_response(response, expected, size, block_size=65536):
    """Read an already authorized raw HTTP response in bounded blocks.

    The caller owns the response and supplies the trusted blob size and SHA.
    """
    if type(block_size) is not int or block_size <= 0:
        raise ValueError("BLOB_INVALID_BLOCK_SIZE")
    if response.status != 200:
        raise ValueError("BLOB_HTTP_STATUS")
    media = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
    if media not in ("application/octet-stream", "application/vnd.github.raw", "application/vnd.github.raw+json", "text/plain"):
        raise ValueError("BLOB_HTTP_MEDIA_TYPE:" + repr(media[:128]))
    if response.headers.get("Content-Encoding", "identity").lower() != "identity":
        raise ValueError("BLOB_HTTP_ENCODING")

    def blocks():
        while True:
            raw = response.read(block_size)
            if not isinstance(raw, bytes) or len(raw) > block_size:
                raise ValueError("BLOB_INVALID_HTTP_BLOCK")
            if not raw:
                return
            yield raw

    return acquire_verified_bytes(blocks(), expected, size)


def acquire_github_blob(repository, expected, size, token, block_size=65536):
    """Fetch an exact GitHub blob using authenticated raw streaming.

    Authorization of the repository, expected identity and size belongs
    to the caller. Redirects are rejected to protect credentials.
    """
    import urllib.request
    import urllib.error

    if not isinstance(repository, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*", repository):
        raise ValueError("BLOB_INVALID_REPOSITORY")
    if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{40}", expected):
        raise ValueError("BLOB_INVALID_IDENTITY")
    if type(size) is not int or size < 0:
        raise ValueError("BLOB_INVALID_SIZE")
    if type(block_size) is not int or block_size <= 0:
        raise ValueError("BLOB_INVALID_BLOCK_SIZE")
    if not isinstance(token, str) or not token or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in token):
        raise ValueError("BLOB_INVALID_TOKEN")

    class RejectRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None

    request = urllib.request.Request(
        f"https://api.github.com/repos/{repository}/git/blobs/{expected}",
        headers={"Authorization": "Bearer " + token,
                 "Accept": "application/vnd.github.raw+json",
                 "Accept-Encoding": "identity",
                 "X-GitHub-Api-Version": "2022-11-28",
                 "User-Agent": "FloppyCert-FCE"},
        method="GET")
    opener = urllib.request.build_opener(RejectRedirect())
    try:
        from fc_api_budget import observe
        with observe('fc_blob_acquisition', request, token) as record:
            with opener.open(request, timeout=30) as response:
                record(response)
                return acquire_raw_response(response, expected, size, block_size)
    except urllib.error.HTTPError as exc:
        exc.close()
        raise ValueError("BLOB_HTTP_STATUS") from None
