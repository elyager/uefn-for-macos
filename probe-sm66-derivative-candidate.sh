#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec /usr/bin/arch -arm64 /usr/bin/python3 "$ROOT/scripts/sm66_derivative_candidate.py" "$@"
