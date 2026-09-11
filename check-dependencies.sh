#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd -P)"
exec /usr/bin/arch -arm64 python3 "$ROOT/scripts/runtime.py" dependencies "$@"
