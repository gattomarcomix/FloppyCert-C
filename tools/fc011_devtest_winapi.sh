#!/usr/bin/env bash
set -euo pipefail
case "${1:-}" in
configure)
set -euo pipefail
cmake -S winapi -B "$RUNNER_TEMP/winapi-build" \
  -DCMAKE_BUILD_TYPE=Release -DWINAPI_THREADS=ON \
  -DWINAPI_SHMEM=ON -DBUILD_TESTING=ON \
  > "$RUNNER_TEMP/winapi-configure.log" 2>&1
;;
build)
set -euo pipefail
cmake --build "$RUNNER_TEMP/winapi-build" --target winapi --parallel 2 --verbose \
  > "$RUNNER_TEMP/winapi-build.log" 2>&1
;;
link)
set -euo pipefail
cmake --build "$RUNNER_TEMP/winapi-build" --parallel 2 --verbose \
  > "$RUNNER_TEMP/winapi-link.log" 2>&1
;;
runtime)
set -euo pipefail
ctest --test-dir "$RUNNER_TEMP/winapi-build" --output-on-failure --timeout 60 \
  > "$RUNNER_TEMP/winapi-runtime.log" 2>&1
;;
*) exit 2 ;;
esac
