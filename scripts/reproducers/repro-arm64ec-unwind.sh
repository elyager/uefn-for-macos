#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
exec /usr/bin/env PYTHONPATH="$ROOT" UEFN_PROJECT_ROOT="$ROOT" \
  python3 -m scripts.reproducers.arm64ec_unwind_repro --macos 26 "$@"
