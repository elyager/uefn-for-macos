#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd -P)"
if [[ "${1:-}" == --check ]]; then
  shift
  exec /usr/bin/arch -arm64 python3 "$ROOT/scripts/runtime.py" check "$@"
fi
exec /usr/bin/arch -arm64 python3 "$ROOT/scripts/runtime.py" launch "$@"
