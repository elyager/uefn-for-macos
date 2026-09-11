#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
exec /usr/bin/arch -arm64 python3 "$ROOT/scripts/native_uefn.py" "$@"
