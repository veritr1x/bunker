#!/usr/bin/env bash
# Python static checks: baseline for the shared runtime tree plus strict checks
# for modules already rewritten/typed. Run from anywhere; tools come from PATH
# (scripts/requirements-static.txt pins versions and typing deps for CI).
# MYPY_PYTHON optionally points mypy at an environment with runtime deps when
# the tools live in a separate virtualenv.
set -euo pipefail
cd "$(dirname "$0")/.."

ruff_bin=${RUFF:-ruff}
mypy_bin=${MYPY:-mypy}
mypy_python=()
if [ -n "${MYPY_PYTHON:-}" ]; then
    mypy_python=(--python-executable "$MYPY_PYTHON")
fi

tests=(
    android/tools/test_http_contract.py
    android/tools/test_bunker_http.py
    android/tools/http_testlib.py
)
"$ruff_bin" check android/app/src/main/python
"$ruff_bin" check --config ruff-tests.toml "${tests[@]}"
"$mypy_bin" --config-file pyproject.toml "${mypy_python[@]}"

strict=(android/app/src/main/python/pod_static.py)
if [ -d android/app/src/main/python/bunker_http ]; then
    strict+=(android/app/src/main/python/bunker_http)
fi
"$ruff_bin" check --config ruff-strict.toml "${strict[@]}"
"$ruff_bin" format --check --config ruff-strict.toml "${strict[@]}"
"$mypy_bin" --config-file mypy-strict.toml "${mypy_python[@]}" "${strict[@]}"
