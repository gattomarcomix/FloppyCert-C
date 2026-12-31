"""Verify the public R5 subset on a checked-out node. No API calls."""
import hashlib
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
spec = json.loads((root / "config/r5_shared.json").read_text())
nodes = json.loads((root / spec["nodes"]).read_text())
if not nodes or len(set(nodes)) != len(nodes):
    raise SystemExit("HOLD invalid nodes")
for name, expected in spec["git_blobs"].items():
    raw = (root / name).read_bytes()
    if hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest() != expected:
        raise SystemExit("HOLD drift " + name)
print("R5 SHARED OK", len(spec["git_blobs"]), "files", len(nodes), "configured nodes")
