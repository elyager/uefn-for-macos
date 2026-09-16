#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUTPUT="$ROOT/.runtime/build-inputs/uefn-window-probe"
mkdir -p "$OUTPUT"
xcrun clang -arch arm64 -fobjc-arc -Wall -Wextra -Werror \
  -framework AppKit -framework QuartzCore \
  "$ROOT/native/macos26/probes/uefn-window-probe.m" \
  -dynamiclib -o "$OUTPUT/libUEFNWindowProbe.dylib"
shasum -a 256 "$OUTPUT/libUEFNWindowProbe.dylib"
