#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd -P)"
if [[ "${1:-}" == --check ]]; then
  shift
  exec /usr/bin/arch -arm64 /usr/bin/env PYTHONPATH="$ROOT" \
    UEFN_PROJECT_ROOT="$ROOT" python3 -m scripts.runtime.runtime check "$@"
fi
exec /usr/bin/arch -arm64 /usr/bin/env PYTHONPATH="$ROOT" \
  UEFN_PROJECT_ROOT="$ROOT" python3 -m scripts.runtime.runtime launch "$@"
