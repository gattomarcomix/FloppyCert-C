#!/usr/bin/env bash
set -euo pipefail
case "${1:-}" in
build)
set -euo pipefail
test "$(git rev-parse HEAD)" = "$SHA"
make clean >/dev/null 2>&1
make -j2 all WITH_SQLITE=0 WITH_INIH=1 GCC_OPT=-O2 >/dev/null 2>&1
test -x babyc
;;
smoke)
set -euo pipefail
printf '%s\n' '#include <stdio.h>' 'int main(void) { printf("FC011_OK\n"); return 0; }' > fc011_smoke.c
timeout 60 ./babyc fc011_smoke.c > "$RUNNER_TEMP/smoke" 2>&1
grep -Fxq FC011_OK "$RUNNER_TEMP/smoke"
;;
*) exit 2 ;;
esac
