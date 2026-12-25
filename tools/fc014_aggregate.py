"""Validate two independent FC013 suites from one Actions run."""
import json
from pathlib import Path
import sys
from fc013_coverage_validator import CONFIGS, sha256_file, validate


def main(root, out, sha):
    expected_folders = {f"fc014-{suite}-{config}" for suite in ("functional", "san") for config in CONFIGS}
    actual_folders = {p.name for p in root.iterdir()}
    if actual_folders != expected_folders or any(not (root / name).is_dir() for name in expected_folders):
        raise ValueError("FC014 artifact matrix mismatch")
    out.mkdir()
    manifest = out / "manifest.json"
    failed = False
    for suite in ("functional", "san"):
        blocks = {}
        for config in CONFIGS:
            folder = root / f"fc014-{suite}-{config}"
            data = (folder / "manifest.json").read_bytes()
            if not manifest.exists():
                manifest.write_bytes(data)
            cell = json.loads((folder / "cell.json").read_bytes())
            if (data != manifest.read_bytes() or cell["candidate_sha"] != sha
                    or cell["configuration"] != config or cell["san"] is not (suite == "san")
                    or cell["manifest_sha256"] != sha256_file(manifest)):
                raise ValueError(f"Invalid evidence for {folder}")
            blocks[config] = cell
        path = out / f"{suite}.json"
        path.write_text(json.dumps(dict(candidate_sha=sha, manifest_sha256=sha256_file(manifest),
                                        configurations=blocks)))
        report = validate(manifest, path, sha)
        report["suite"] = suite
        print(json.dumps(report))
        (out / f"{suite}-report.json").write_text(json.dumps(report, indent=2))
        if report["overall_status"] != "PASS":
            failed = True
    if failed:
        raise ValueError("FC013 failed for one or more suites; reports retained")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
