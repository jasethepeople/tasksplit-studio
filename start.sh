#!/usr/bin/env bash
# Start TaskSplit Studio locally (loopback only).
# Port defaults to 8765; override with TASKSPLIT_PORT. Data lives in data/
# unless TASKSPLIT_DATA_DIR points elsewhere.
set -euo pipefail
cd "$(dirname "$0")"
exec python3 -m backend.server
