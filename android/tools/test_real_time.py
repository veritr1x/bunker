"""Run the phone battle adapter and touch tests without a simulator or game data."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "app/src/main/cpp"


@pytest.mark.skipif(not shutil.which("c++"), reason="needs a C++17 compiler")
class TestRealTime:
    def test_mobile_controls_and_wave_transitions(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / ("battle.exe" if os.name == "nt" else "battle")
            # Avoid picking up another MinGW runtime from the Windows session.
            link = ["-static"] if os.name == "nt" else []
            subprocess.run(  # noqa: S603 - fixed argv of local C++ test build
                [  # noqa: S607 - c++ resolved from PATH via skipif
                    "c++",
                    "-std=c++17",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    "-fno-rtti",
                    "-fno-exceptions",
                    "-I",
                    str(SOURCE),
                    str(HERE / "real_time_test.cpp"),
                    *link,
                    "-o",
                    str(exe),
                ],
                check=True,
            )
            subprocess.run([str(exe)], cwd=tmp, check=True)  # noqa: S603
