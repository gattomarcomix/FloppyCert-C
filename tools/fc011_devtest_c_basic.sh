#!/usr/bin/env bash
set -euo pipefail
if [[ "$TEST" == "ABI001-T03" ]]; then
  test -f verification/abi_ffi_b009/run_jsonb_first.py
  test -f verification/night1496/upstream/speedtest1.c
  mkdir -p "$RUNNER_TEMP/abi001-t03"
  python3 verification/abi_ffi_b009/run_jsonb_first.py --root "$PWD" --binary "$PWD/babyc" --out "$RUNNER_TEMP/abi001-t03" --accel 0 --timeout 60
  python3 verification/abi_ffi_b009/run_jsonb_first.py --root "$PWD" --binary "$PWD/babyc" --out "$RUNNER_TEMP/abi001-t03" --accel 1 --timeout 60
  cat "$RUNNER_TEMP/abi001-t03/json_bytecode_0.json"
  cat "$RUNNER_TEMP/abi001-t03/json_bytecode_1.json"
elif [[ "$TEST" == "F0_REACHABLE_RECIPE_CENSUS" ]]; then
  test -f verification/abi_ffi_d003/run_reachable_recipe_census.py
  python3 verification/abi_ffi_d003/run_reachable_recipe_census.py --out "$RUNNER_TEMP/census.json"
else
  printf '%s\n' '#include <stdio.h>' 'int main(void) { printf("FC011_OK\n"); return 0; }' > fc011_smoke.c
  timeout 60 ./babyc fc011_smoke.c > "$RUNNER_TEMP/smoke" 2>&1
  grep -Fxq FC011_OK "$RUNNER_TEMP/smoke"
fi
