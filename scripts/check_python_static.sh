#!/usr/bin/env bash
# Compatibility wrapper for Unix. The cross-platform runner is
# scripts/check_python_static.py, executed in the uv environment.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
cd "$root"
exec uv run --locked python scripts/check_python_static.py "$@"
