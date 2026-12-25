"""Run the native controller's tests (the D-pad focus on the game's own controls) without a game."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "app/src/main/cpp"


@pytest.mark.skipif(not shutil.which("c++"), reason="needs a C++17 compiler")
class TestNativePad:
    @pytest.fixture
    def run_test(self):
        def run(name):
            with tempfile.TemporaryDirectory() as tmp:
                exe = Path(tmp) / (name + (".exe" if os.name == "nt" else ""))
                link = ["-static"] if os.name == "nt" else ["-pthread"]
                subprocess.run(  # noqa: S603  # fixed test command
                    [  # noqa: S607  # PATH tool
                        "c++",
                        "-std=c++17",
                        "-Wall",
                        "-Wextra",
                        "-Werror",
                        "-I",
                        str(SOURCE),
                        str(HERE / f"{name}.cpp"),
                        *link,
                        "-o",
                        str(exe),
                    ],
                    check=True,
                )
                subprocess.run([str(exe)], cwd=tmp, check=True)  # noqa: S603  # fixed test command

        return run

    def test_shared_rules(self, run_test):
        run_test("native_pad_rules_test")

    def test_game_side(self, run_test):
        run_test("native_pad_game_test")

    def test_phone_bridge(self, run_test):
        run_test("native_pad_bridge_test")
