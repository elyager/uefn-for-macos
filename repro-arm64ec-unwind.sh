#!/bin/sh
set -eu
cd "$(dirname "$0")"
exec python3 scripts/arm64ec_unwind_repro.py --macos 26 "$@"
