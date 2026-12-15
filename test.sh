#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")"

python3 -m unittest tests.test_backend tests.test_catalogs -v
