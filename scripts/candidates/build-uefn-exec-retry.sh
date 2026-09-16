#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
NTDLL="$ROOT/.runtime/vkmt-macos-26/wine/build-ec/dlls/ntdll/aarch64-windows/ntdll.dll"
EXPECTED=60e50074e6ff32694581aea2c54667c39c92b9aee65ec75daf4c69f86a5c88c7
# The wait-scope candidate changes only RVA d20e0..d21cc; retry code is unchanged.
WAIT_SCOPE=e860aea37efa13373563c632f483a196f43901b58a5629fdc304f2f85b72b992
ACTUAL="$(/usr/bin/shasum -a 256 "$NTDLL")"
if [[ "${ACTUAL%% *}" != "$EXPECTED" && "${ACTUAL%% *}" != "$WAIT_SCOPE" ]]; then
  echo "Unsupported Wine ntdll; this diagnostic retry requires the tested native image." >&2
  exit 1
fi
OUTPUT="$ROOT/.runtime/build-inputs/ntdll-exec-retry"
mkdir -p "$OUTPUT"
/usr/bin/xcrun clang -arch arm64 -dynamiclib -O2 -Wall -Wextra -Werror \
  "$ROOT/native/macos26/shims/ntdll-exec-retry.c" -o "$OUTPUT/libUEFNExecRetry.dylib"
/usr/bin/lipo "$OUTPUT/libUEFNExecRetry.dylib" -verify_arch arm64
/usr/bin/shasum -a 256 "$OUTPUT/libUEFNExecRetry.dylib"
echo "Candidate only: expects the tested ntdll mapping at 0x6fffff960000."
