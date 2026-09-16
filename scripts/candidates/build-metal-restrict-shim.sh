#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
if [[ "$ROOT" == /Users/* ]]; then
  ROOT="/System/Volumes/Data$ROOT"
fi
OUTPUT="$ROOT/.runtime/build-inputs/metal-restrict-shim"
mkdir -p "$OUTPUT"
/usr/bin/xcrun clang -arch arm64 -dynamiclib -fobjc-arc \
  -Wall -Wextra -Werror -framework Foundation -framework Metal \
  "$ROOT/native/macos26/shims/metal-array-restrict-shim.m" \
  -o "$OUTPUT/libUEFNMetalRestrict.dylib"
/usr/bin/shasum -a 256 "$OUTPUT/libUEFNMetalRestrict.dylib"
