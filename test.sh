#!/usr/bin/env bash
# Run the TaskSplit Studio automated test suite (standard library only).
set -euo pipefail
cd "$(dirname "$0")"
exec python3 -m unittest tests.test_backend -v "$@"
