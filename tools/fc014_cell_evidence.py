#!/usr/bin/env python3
"""Convert real FULL cell captures into minimal FC013 evidence."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

def require(ok, message):
    if not ok:
        raise ValueError(message)

def write(path, obj):
    path.write_text(json.dumps(obj, sort_keys=True, indent=2) + "\n")

def main():
    p = argparse.ArgumentParser()
    p.add_argument("source", type=Path)
    p.add_argument("cell", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("sha")
    p.add_argument("config", choices=("linear-off","linear-on","bytecode-off","bytecode-on"))
    p.add_argument("--san", action="store_true")
    a = p.parse_args()
    require(subprocess.check_output(["git","-C",str(a.source),"rev-parse","HEAD"],text=True).strip()==a.sha,"SHA mismatch")
    mode, accel = a.config.split("-")
    accel = "1" if accel=="on" else "0"
    tests = sorted(x.stem for x in (a.source/"tests").glob("*.c") if x.with_suffix(".expect").is_file())
    require(len(tests) > 1,"empty canonical test set")
    captured = json.loads((a.cell/"manifest.json").read_text())
    expected = [{"test": name, "source_sha256": hashlib.sha256((a.source/"tests"/(name+".c")).read_bytes()).hexdigest(),
                 "expect_sha256": hashlib.sha256((a.source/"tests"/(name+".expect")).read_bytes()).hexdigest()} for name in tests]
    require(captured["sha"] == a.sha and captured["san"] is a.san and captured["mode"] == mode.upper()
            and captured["accel"] == accel and captured["tests"] == expected, "source manifest mismatch")
    result=json.loads((a.cell/"result.json").read_text())
    require(result["sha"]==a.sha and result["mode"]==mode.upper() and result["accel"]==accel and result["san"] is a.san,"cell identity")
    require(result["complete"] is True and result["expected"]==len(tests) and result["observed"]==len(tests),"incomplete cell")
    rows=[json.loads(line) for line in (a.cell/"cases.jsonl").read_text().splitlines()]
    require(sorted(r["test"] for r in rows)==tests,"coverage mismatch")
    evidence_rows=[]
    counts={"pass":0,"fail":0,"timeout":0}
    for r in rows:
        valid_returncode = (
            isinstance(r["returncode"], int)
            and ((r["timed_out"] is True and r["returncode"] < 0)
                 or (r["timed_out"] is False and 0 <= r["returncode"] < 0xC0000000))
        )
        require(r["mode"] == mode.upper() and r["accel"] == accel and isinstance(r["stderr"], str)
                and isinstance(r["matched"], bool) and isinstance(r["timed_out"], bool)
                and valid_returncode, "case identity or exit")
        diagnostic=re.search(r"AddressSanitizer|LeakSanitizer|UndefinedBehaviorSanitizer|runtime error:",r.get("stderr") or "")
        if r["timed_out"]:
            status="TIMEOUT"; counts["timeout"]+=1
        elif diagnostic or not r["matched"]:
            status="FAIL"; counts["fail"]+=1
        else:
            status="PASS"; counts["pass"]+=1
        evidence_rows.append({"id":r["test"],"status":status,
                              "diagnostic":diagnostic[0] if diagnostic else "",
                              "returncode":r["returncode"],"timed_out":bool(r["timed_out"])})
    a.output.mkdir(parents=True,exist_ok=False)
    manifest=a.output/"manifest.json"
    write(manifest,{"tests":tests})
    write(a.output/"cell.json",{"candidate_sha":a.sha,"manifest_sha256":hashlib.sha256(manifest.read_bytes()).hexdigest(),
                                "san":a.san,"configuration":a.config,"results":evidence_rows,
                                "summary":counts,"runner_rc":result["runner_rc"],
                                "complete":result["complete"],"expected":result["expected"],"observed":result["observed"]})

if __name__=="__main__":
    main()
