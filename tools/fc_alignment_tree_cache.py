"""Candidate per-tick immutable Git tree cache; no production wiring."""
import copy
import hashlib
import json
import os
import tempfile
from pathlib import Path
import re

SHA = re.compile(r"[0-9a-f]{40}")


class TreeCache:
    def __init__(self, fetch):
        self.fetch = fetch
        self.entries = {}
        self.hits = 0
        self.misses = 0

    def get(self, repo, sha, token):
        if not isinstance(sha, str) or not SHA.fullmatch(sha):
            raise ValueError("ALIGNMENT_INVALID_TREE_SHA")
        # Keep repository boundaries: a cached tree must not bypass access checks.
        key = (repo, sha)
        if key in self.entries:
            self.hits += 1
            return copy.deepcopy(self.entries[key])
        self.misses += 1
        result = self.fetch(repo, "/git/trees/" + sha, token)
        if (not isinstance(result, dict) or result.get("sha") != sha
                or result.get("truncated") is not False
                or not isinstance(result.get("tree"), list)):
            raise ValueError("ALIGNMENT_INCOMPLETE_TREE:" + repo)
        self.entries[key] = copy.deepcopy(result)
        return copy.deepcopy(result)

def verify_tree(result, sha):
    """Reconstruct the canonical Git tree object from a complete REST response."""
    if not SHA.fullmatch(sha) or result.get("sha") != sha or result.get("truncated") is not False:
        raise ValueError("ALIGNMENT_INVALID_TREE")
    entries = []
    names = set()
    modes = {"040000": "tree", "100644": "blob", "100755": "blob",
             "120000": "blob", "160000": "commit"}
    for item in result["tree"]:
        name = item["path"].encode("utf-8")
        mode, oid = item["mode"], item["sha"]
        if (not name or b"/" in name or b"\0" in name or name in names
                or name in (b".", b"..") or modes.get(mode) != item["type"]
                or mode not in modes or not SHA.fullmatch(oid)):
            raise ValueError("ALIGNMENT_INVALID_TREE_ENTRY")
        names.add(name)
        entries.append((name + (b"/" if mode == "040000" else b""),
                        mode.lstrip("0").encode() + b" " + name + b"\0" + bytes.fromhex(oid)))
    raw = b"".join(value for _, value in sorted(entries))
    actual = hashlib.sha1(b"tree " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    if actual != sha:
        raise ValueError("ALIGNMENT_TREE_HASH_MISMATCH")
    return result


class PersistentTreeCache:
    """Candidate local store; caller must independently authorize repository access."""
    def __init__(self, fetch, root):
        self.fetch = fetch
        self.root = Path(root)
        self.hits = self.misses = 0

    def get(self, repo, sha, token):
        if not isinstance(sha, str) or not SHA.fullmatch(sha):
            raise ValueError("ALIGNMENT_INVALID_TREE_SHA")
        if not isinstance(repo, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", repo):
            raise ValueError("ALIGNMENT_INVALID_REPOSITORY")
        path = self.root / repo / (sha + ".json")
        try:
            result = verify_tree(json.loads(path.read_text(encoding="utf-8")), sha)
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            self.misses += 1
        else:
            self.hits += 1
            return result
        result = self.fetch(repo, "/git/trees/" + sha, token)
        try:
            verify_tree(result, sha)
        except (ValueError, TypeError, KeyError, AttributeError):
            # Preserve the original audit's validation and error semantics.
            # Unverifiable responses are never persisted or reused.
            return result
        tmp = None
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as f:
                tmp = f.name
                json.dump(result, f, sort_keys=True)
            os.replace(tmp, path)
        except OSError:
            pass
        finally:
            if tmp:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
        return result
