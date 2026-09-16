#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec "$ROOT/scripts/candidates/rebuild-uefn-sm6-vkd3d.sh" "$@"
