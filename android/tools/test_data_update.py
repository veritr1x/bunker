"""When the launchers update the game data before the server starts (DataUpdate.java on Android, LunarTools.m on iOS).

The Java test needs a JDK (javac and java on PATH).
"""

import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
JAVA = ROOT / "android/app/src/main/java/org/veritr1x/bunker/DataUpdate.java"
IOS = ROOT / "ios/launcher/LunarTools.m"
PYTHON = ROOT / "android/app/src/main/python/android_patcher.py"


@pytest.fixture
def needed():
    def check(saves=None, tools=None):
        saves = {} if saves is None else saves
        tools = {} if tools is None else tools
        with tempfile.TemporaryDirectory() as tmp:
            for folder, files in (("saves", saves), ("tools", tools)):
                for name, text in files.items():
                    (Path(tmp) / folder / name).parent.mkdir(parents=True, exist_ok=True)
                    (Path(tmp) / folder / name).write_text(text)
            main = Path(tmp) / "Main.java"
            main.write_text(
                "package org.veritr1x.bunker;\npublic class Main { public static void main(String[] args) {\n"
                "System.out.println(DataUpdate.needed(new java.io.File(args[0]), new java.io.File(args[1]), args[2]));\n} }\n"
            )
            subprocess.run(["javac", "-d", tmp, str(JAVA), str(main)], check=True)  # noqa: S603, S607
            out = subprocess.run(  # noqa: S603
                ["java", "-cp", tmp, "org.veritr1x.bunker.Main", f"{tmp}/saves", f"{tmp}/tools", "1.6.3"],  # noqa: S607
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
        return out == "true"

    return check


@pytest.mark.skipif(not (shutil.which("javac") and shutil.which("java")), reason="needs a JDK")
class TestAndroid:
    def test_no_calendar_and_no_preset_needs_nothing(self, needed):
        assert not needed()

    def test_calendar_never_updated_needs_an_update(self, needed):
        assert needed({"calendar.json": "{}"})

    def test_preset_never_updated_needs_an_update(self, needed):
        assert needed(tools={"patcher/active.json": "{}"})

    def test_shipped_language_never_updated_needs_an_update(self, needed):
        # Pod Programs › Language: a shipped pack the update may have revised
        assert needed(tools={"language.json": "{}"})

    def test_updated_for_another_version_needs_an_update(self, needed):
        assert needed({"calendar.json": "{}", "data.updated": "1.6.2"})

    def test_updated_for_this_version_needs_nothing(self, needed):
        assert not needed({"data.updated": "1.6.3\n"}, {"patcher/active.json": "{}"})


class TestPlatforms:
    def test_ios_and_python_use_the_same_files(self):
        java, ios = JAVA.read_text(), IOS.read_text()
        for name in ("calendar.json", "patcher/active.json", "language.json", "data.updated"):
            assert f'"{name}"' in java
            assert f'@"{name}"' in ios
        assert 'config.GAME_DB_PATH.parent / "data.updated"' in PYTHON.read_text()
        assert 'folder() / "active.json"' in PYTHON.read_text()
