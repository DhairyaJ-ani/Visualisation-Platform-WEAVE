#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PORT="${STUB_PORT:-8000}"
python3 "$ROOT/scripts/stub_api.py" --port "$PORT"

