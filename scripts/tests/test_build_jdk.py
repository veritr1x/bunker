"""build.py runs Gradle with any JDK 17 or newer (Java itself is compiled with a JDK 21 toolchain, android/app/build.gradle).

An older or missing java is replaced by an installed JDK 21 (or 17), or the build stops saying what to install.
"""

from pathlib import Path

import pytest
from build import choose_jdk, java_major


class TestJavaVersion:
    def test_reads_the_major_version(self):
        assert java_major('openjdk version "26.0.1" 2026-04-21\nOpenJDK Runtime Environment Homebrew') == 26
        assert java_major('openjdk version "21.0.5" 2024-10-15 LTS') == 21
        assert java_major('java version "17" 2021-09-14 LTS') == 17
        assert java_major('java version "1.8.0_392"') == 8

    def test_unreadable(self):
        assert java_major("") is None
        assert java_major("command not found") is None


class TestChooseJdk:
    def test_17_and_newer_are_kept(self):
        for major in (17, 21, 25, 26, 30):
            assert choose_jdk(major, [(Path("/jdk21"), 21)]) is None

    def test_an_older_java_is_replaced_by_21(self):
        assert choose_jdk(11, [(Path("/jdk17"), 17), (Path("/jdk8"), 8), (Path("/jdk21"), 21)]) == Path("/jdk21")

    def test_otherwise_the_newest_installed(self):
        assert choose_jdk(8, [(Path("/jdk17"), 17), (Path("/jdk26"), 26)]) == Path("/jdk26")

    def test_no_java_at_all(self):
        assert choose_jdk(None, [(Path("/jdk21"), 21)]) == Path("/jdk21")

    def test_nothing_suitable(self):
        with pytest.raises(LookupError):
            choose_jdk(11, [(Path("/jdk11"), 11), (Path("/jdk8"), 8)])
