#!/usr/bin/env python3
"""Run Ruff and mypy checks.

Run it inside the uv environment: `uv run python
scripts/check_python_static.py` (or directly after `direnv allow`). RUFF, MYPY and
MYPY_PYTHON environment variables can still override the tool paths.
"""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
TEST_FILES = (
    "android/tools/test_http_contract.py",
    "android/tools/test_bunker_http.py",
    "android/tools/http_testlib.py",
)


def _tool(name: str, configured: str | None) -> str:
    if configured:
        return configured
    suffix = ".exe" if os.name == "nt" else ""
    candidate = Path(sys.executable).parent / f"{name}{suffix}"
    if candidate.is_file():
        return str(candidate)
    found = shutil.which(name)
    if found:
        return found
    raise RuntimeError(f"{name} is not installed; run `uv sync --locked` first")


def run_static() -> int:
    ruff = _tool("ruff", os.environ.get("RUFF"))
    mypy = _tool("mypy", os.environ.get("MYPY"))
    mypy_python: list[str] = []
    if os.environ.get("MYPY_PYTHON"):
        mypy_python = ["--python-executable", os.environ["MYPY_PYTHON"]]

    def run(command: list[str]) -> None:
        subprocess.run(command, cwd=ROOT, check=True)

    run([ruff, "check", "android/app/src/main/python"])
    run([ruff, "check", *TEST_FILES])
    run([mypy, "--config-file", "pyproject.toml", *mypy_python])

    strict = ["android/app/src/main/python/pod_static.py"]
    if (ROOT / "android/app/src/main/python/bunker_http").is_dir():
        strict.append("android/app/src/main/python/bunker_http")
    # Clear pyproject's legacy/test per-file ignores so the strict Ruff profile
    # applies to the owned production modules.
    run([ruff, "check", "--config", "lint.per-file-ignores = {}", *strict])
    run([ruff, "format", "--check", *strict])
    run([mypy, "--config-file", "pyproject.toml", *mypy_python, *strict])
    return 0


def main() -> int:
    return run_static()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"check_python_static: {error}", file=sys.stderr)
        sys.exit(1)
