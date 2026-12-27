"""Shared pytest setup for scripts/tests."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPO_PATHS = (
    ROOT / "scripts",
    ROOT / "scripts/notice_tools",
    ROOT / "scripts/deck_tools",
    ROOT / "android/tools",
    ROOT / "app",
    ROOT / "upstream/lunar-base/tools",
    ROOT / ".build/notice-audit/python",
)


def pytest_configure(config):
    for path in REPO_PATHS:
        value = str(path)
        if value not in sys.path:
            sys.path.insert(0, value)
