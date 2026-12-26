"""Native mobile display tests. The EGL test uses offscreen Mesa when present."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

CC = shutil.which("cc") or shutil.which("gcc") or "cc"
TOOLS = Path(__file__).resolve().parent
CPP = TOOLS.parents[1] / "native"
HAVE_CC = bool(shutil.which("cc") or shutil.which("gcc"))


@pytest.mark.skipif(not HAVE_CC, reason="needs a C compiler")
class TestScene:
    @pytest.fixture(autouse=True)
    def _scene_dir(self, tmp_path):
        self.dir = tmp_path

    @pytest.fixture
    def build(self, _scene_dir):
        def make(test, *extra):
            binary = self.dir / (test + (".exe" if os.name == "nt" else ""))
            subprocess.run(  # noqa: S603
                [
                    CC,
                    "-std=c11",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    "-I",
                    str(CPP),
                    str(TOOLS / (test + ".c")),
                    *extra,
                    "-o",
                    str(binary),
                    "-lm",
                ],
                check=True,
            )
            return binary

        return make

    @pytest.mark.skipif(os.name == "nt", reason="needs a POSIX C toolchain (-pthread)")
    def test_workers_wait_for_unity(self, build):
        subprocess.run([build("test_unity_start", CPP / "unity_start.c", "-pthread")], check=True)  # noqa: S603 - fixed test command

    def test_shared_mobile_lighting(self, build):
        profile = self.dir / "display.conf"
        profile.write_text(
            "hdr=on\nhdr_peak=950\nhdr_paper=260\nhdr_ui=210\nhdr_color=100\n"
            "hdr_hue=-90\nhdr_warmth=-55\nhdr_contrast=125\nhdr_midtones=140\n"
            "shadow_map=4096\nshadow_strength=120\nshadow_detail=25\n"
        )
        off = self.dir / "off.conf"
        off.write_text(
            "shadows=off\nshadow_map=4096\nshadow_strength=120\nshadow_detail=25\nhdr=unknown\nhdr_color=999999999999\nhdr_hue=-181\n"
        )
        subprocess.run([build("test_scene_lighting"), profile, off], check=True)  # noqa: S603 - fixed test command

    @pytest.mark.skipif(
        not (Path("/usr/include/EGL/egl.h").exists() and Path("/usr/include/GLES3/gl3.h").exists()),
        reason="needs the EGL and GLES development packages",
    )
    def test_gles_pixels_and_state(self, build):
        binary = build("test_scene_gles", CPP / "render/scene_gles.c", CPP / "render/scene_lighting.c", "-lEGL", "-lGLESv2")
        result = subprocess.run(  # noqa: S603 - fixed test command
            [binary], env={**os.environ, "EGL_PLATFORM": "surfaceless", "LIBGL_ALWAYS_SOFTWARE": "1"}, check=False
        )
        if result.returncode == 77:
            pytest.skip("no surfaceless EGL driver")
        assert result.returncode == 0
