#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd -P)"
exec /usr/bin/arch -arm64 python3 "$ROOT/bin/run-mullion-uefn.py" --rosetta \
  --state-dir "$ROOT/.runtime/metalsharp" \
  --game "$ROOT/.runtime/apple-silicon/prefix/drive_c/Program Files/Epic Games/Fortnite" "$@"
