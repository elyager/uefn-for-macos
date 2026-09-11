#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd -P)"
if [ "$#" -ne 2 ] || [ "$1" != "--macos" ] || [ "$2" != "26" ]; then
  echo "usage: $0 --macos 26" >&2
  exit 2
fi
exec /usr/bin/arch -arm64 python3 "$ROOT/scripts/macos26_builder.py"
