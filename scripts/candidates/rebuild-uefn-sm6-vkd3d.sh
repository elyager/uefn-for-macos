#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
if [[ "$ROOT" == /Users/* ]]; then
  ROOT="/System/Volumes/Data$ROOT"
fi
exec /usr/bin/arch -arm64 /usr/bin/env PYTHONPATH="$ROOT" \
  UEFN_PROJECT_ROOT="$ROOT" python3 -m scripts.candidates.uefn_sm6_vkd3d "$@"
