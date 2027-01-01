"""Private in-memory intake only. Never serialize this request to a public queue."""
import base64
import hashlib
from pathlib import Path
import re
import subprocess
import tempfile
import uuid

from fc011_production_admission import admit
from fc011_devtest_queue import validate_queue
from fc_blob_identity import git_blob_sha


def check(ok):
    if not ok:
        raise ValueError("private patch rejected")


def git(root, *args, data=None):
    return subprocess.run(["git", *args], cwd=root, input=data, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, check=True, timeout=90).stdout


def build(root):
    name = "fc011-" + uuid.uuid4().hex
    quiet = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        run = subprocess.run([
            "docker", "run", "--rm", "--name", name, "--network=none", "--read-only",
            "--user=65534:65534", "--cap-drop=ALL", "--security-opt=no-new-privileges",
            "--memory=3g", "--cpus=2", "--pids-limit=256", "--log-driver=none",
            "--mount", "type=bind,src=" + str(root) + ",dst=/src,readonly",
            "--tmpfs", "/tmp:rw,exec,size=1g,mode=1777", "gcc:14", "sh", "-ec",
            "cp -R /src/. /tmp/ && cd /tmp && make WITH_SQLITE=0 WITH_INIH=1 GCC_OPT=-O2"
        ], timeout=300, **quiet)
        check(run.returncode not in (125, 126, 127))
        return run.returncode == 0
    finally:
        subprocess.run(["docker", "rm", "-f", name], timeout=20, **quiet)


def execute(source, queue, rid, sha, registry, lookup_authenticated, live_head, *, delta=None):
    """Use a trusted fresh checkout and independent admission and branch readers."""
    row = validate_queue(queue, rid, sha, "patch_exec_private_build")
    check(admit(row, registry, lookup_authenticated))
    return isolated_build(source, sha, row["patch_exec"], delta, live_head,
                          lambda: admit(row, registry, lookup_authenticated))


def isolated_build(source, sha, m, delta, live_head, authorized):
    check(m["publication_authorized"] is False and authorized())
    check(type(m.get("patch_version")) is int and m["patch_version"] == 2)
    if delta is not None:
        check("path" not in m and "patch_base64" not in m and delta.startswith(b"--- a/"))
        check(git_blob_sha(delta) == m["patch_blob"])
        m = dict(m, path=delta.split(b"\n", 1)[0][6:].decode(),
                 patch_base64=base64.b64encode(delta).decode())
    path = m["path"]
    check(re.fullmatch(r"(?:[A-Za-z0-9_][A-Za-z0-9_.-]*/)*[A-Za-z0-9_][A-Za-z0-9_.-]*\.[ch]", path))
    check(type(m["patch_base64"]) is str and len(m["patch_base64"]) <= 87384)
    patch = base64.b64decode(m["patch_base64"], validate=True)
    check(type(m["patch_size"]) is int and 0 < len(patch) == m["patch_size"] <= 65536)
    check(hashlib.sha256(patch).hexdigest() == m["patch_sha256"])
    check(patch.startswith(f"--- a/{path}\n+++ b/{path}\n@@ ".encode()))
    check(patch.endswith(b"\n") and b"\0" not in patch and b"\r" not in patch)
    patch.decode("utf8")
    check(git(source, "rev-parse", "HEAD").strip().decode() == sha)
    check(live_head(m["repository"], m["branch"]) == sha)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "src"
        git(source, "clone", "--quiet", "--no-local", "--no-checkout", "--", str(Path(source).resolve()), str(root))
        git(root, "checkout", "--quiet", "--detach", sha)
        target = root / path
        check(target.resolve() == target and target.is_file() and target.stat().st_size <= 524288)
        check(git_blob_sha(target.read_bytes()) == m["preimage"])
        stats = git(root, "apply", "--numstat", "-z", "-", data=patch)
        check(re.fullmatch(rb"[0-9]+\t[0-9]+\t" + re.escape(path.encode()) + b"\0", stats))
        git(root, "apply", "--index", "-", data=patch)
        check(git(root, "diff", "--cached", "--name-only", "-z") == path.encode() + b"\0")
        check(target.stat().st_size <= 524288 and git_blob_sha(target.read_bytes()) == m["expected_postimage"])
        import shutil
        shutil.rmtree(root / ".git")
        check(authorized() and live_head(m["repository"], m["branch"]) == sha)
        return "PASS" if build(root) else "FAIL"
