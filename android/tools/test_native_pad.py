#!/usr/bin/env python3
"""Run the native controller's tests (the D-pad focus on the game's own controls) without a game."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "app/src/main/cpp"


@unittest.skipUnless(shutil.which("c++"), "needs a C++17 compiler")
class NativePad(unittest.TestCase):
    def run_test(self, name):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / (name + (".exe" if os.name == "nt" else ""))
            link = ["-static"] if os.name == "nt" else ["-pthread"]
            subprocess.run(["c++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I", str(SOURCE),
                            str(HERE / f"{name}.cpp"), *link, "-o", str(exe)], check=True)
            subprocess.run([str(exe)], cwd=tmp, check=True)

    def test_shared_rules(self):
        self.run_test("native_pad_rules_test")

    def test_game_side(self):
        self.run_test("native_pad_game_test")

    def test_phone_bridge(self):
        self.run_test("native_pad_bridge_test")


if __name__ == "__main__":
    unittest.main()
