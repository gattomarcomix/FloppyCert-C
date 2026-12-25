"""Selector-specific DEV_TEST contract resolver, independent of node identity."""
import os

def resolve_contract(test, r, output):
    mode, accels, san, timeout, test_id, static = "LINEAR", ["1"], False, 60, "", False
    if test in ("2358_vm_mono_wide_fibonacci", "2387_expr_relational"):
        ex = r.get("execution") or {}
        tests = ex.get("tests")
        allowed_tests = {"2358_vm_mono_wide_fibonacci", "2387_expr_relational"}
        if (ex.get("executor") != "BYTECODE" or ex.get("accel") != ["0", "1"]
            or ex.get("sanitizers") is None
            or not {"ASan", "UBSan"}.issubset(set(ex.get("sanitizers", [])))
            or ex.get("timeout_seconds") != 60 or not isinstance(tests, list)
            or not tests or test not in tests or not set(tests).issubset(allowed_tests)):
            raise SystemExit("invalid_line2_san_execution_contract")
        mode, accels, san, timeout = "BYTECODE", ["0", "1"], True, 60
        test_id = ",".join(item.split("_", 1)[0] for item in tests)
    elif test == "1770_vm_cfg_proof_reuse":
        ex = r.get("execution") or {}
        if (ex.get("executor") != "LINEAR" or ex.get("accel") != ["0", "1"]
            or ex.get("timeout_seconds") != 60 or ex.get("tests") != [test]):
            raise SystemExit("invalid_1770_execution_contract")
        mode, accels, san, timeout, test_id, static = "LINEAR", ["0", "1"], False, 60, "1770", True
    elif test == "2522_ini_get_bytecopy_source":
        ex = r.get("execution") or {}
        if (ex.get("executor") != "LINEAR" or ex.get("accel") != ["0", "1"]
            or ex.get("timeout_seconds") != 60 or ex.get("tests") != [test]
            or ex.get("sanitizers") not in (None, [])):
            raise SystemExit("invalid_2522_ini_execution_contract")
        mode, accels, san, timeout, test_id = "LINEAR", ["0", "1"], False, 60, "2522"
    elif test == "2601_vm_recursive_profile":
        ex = r.get("execution") or {}
        if (ex.get("executor") != "BYTECODE" or ex.get("accel") != ["0", "1"]
            or ex.get("sanitizers") is None
            or not {"ASan", "UBSan"}.issubset(set(ex.get("sanitizers", [])))
            or ex.get("timeout_seconds") != 60 or ex.get("tests") != [test]
            or ex.get("profile_make_variable") != "BABYC_PERF106_R18_PROFILE=1 BABYC_PERF106_R23_PROFILE=1"):
            raise SystemExit("invalid_2601_profile_execution_contract")
        mode, accels, san, timeout, test_id = "BYTECODE", ["0", "1"], True, 60, "2601"
    elif test in ("", "smoke", "build"):
        if r.get("execution"):
            raise SystemExit("legacy_selector_must_not_override_execution")
    expected_count = None
    if test in ("abi_ffi_b009_repeat_gate", "fc013_aggregate_cells"):
        expected_count = (r.get("execution") or {}).get("expected_test_count")
        if type(expected_count) is not int or expected_count < 1:
            raise SystemExit("missing_or_invalid_expected_test_count")
    if test == "app110_linear_member_extent":
        ex = r.get("execution") or {}
        expected_count = ex.get("expected_test_count")
        if (type(expected_count) is not int or expected_count != 3
            or ex.get("command") != "python3 -m unittest -v verification/abi_ffi_b005/test_app110_linear_member_extent.py"
            or ex.get("timeout_seconds") != 60 or ex.get("tests") != [test]):
            raise SystemExit("invalid_APP110_execution_contract")
    with open(output, "a") as out:
        if expected_count is not None:
            out.write("expected_test_count=%d\n" % expected_count)
        out.write("mode=%s\n" % mode)
        out.write("accels=%s\n" % ",".join(accels))
        out.write("san=%s\n" % ("1" if san else "0"))
        out.write("timeout=%d\n" % timeout)
        out.write("test_id=%s\n" % test_id)
        out.write("static=%s\n" % ("1" if static else "0"))
