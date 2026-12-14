#!/usr/bin/env bash
# Build the production ZIP package: dist/tasksplit-studio.zip
# The packaging logic lives in scripts/build_package.py.
set -euo pipefail
cd "$(dirname "$0")"
exec python3 scripts/build_package.py "$@"
