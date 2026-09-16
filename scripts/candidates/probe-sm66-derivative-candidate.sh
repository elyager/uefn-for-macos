#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
exec /usr/bin/arch -arm64 /usr/bin/env PYTHONPATH="$ROOT" \
  UEFN_PROJECT_ROOT="$ROOT" /usr/bin/python3 -m \
  scripts.candidates.sm66_derivative_candidate "$@"
