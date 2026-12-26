"""Pytest setup: the game-APK test helpers live with the other tests in android/tests."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "android/tests"))
