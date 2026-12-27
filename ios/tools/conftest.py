"""Shared pytest setup for the iOS tools tests."""

import sys
import warnings
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
REPO_PATHS = (
    ROOT / "ios/tools",
    ROOT / "ios/python",
    ROOT / "app",
    ROOT / "android/tools",
    ROOT / "android/tests",
)


def pytest_configure(config):
    """Expose repository Python modules without each test mutating sys.path."""
    for path in REPO_PATHS:
        value = str(path)
        if value not in sys.path:
            sys.path.insert(0, value)


@pytest.fixture
def warn_partial_windows(request):
    """Warn at the end of the run when a test skips Windows-incompatible assertions."""

    def warn(reason):
        warnings.warn(
            f"WARNING: {request.node.nodeid} did not run all assertions due to running on Windows ({reason})",
            pytest.PytestWarning,
            stacklevel=2,
        )

    return warn
