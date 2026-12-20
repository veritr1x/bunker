"""Shared pytest setup for the iOS tools tests."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPO_PATHS = (
    ROOT / "ios/tools",
    ROOT / "ios/python",
    ROOT / "android/app/src/main/python",
    ROOT / "android/tools",
)


def pytest_configure(config):
    """Expose repository Python modules without each test mutating sys.path."""
    for path in REPO_PATHS:
        value = str(path)
        if value not in sys.path:
            sys.path.insert(0, value)
