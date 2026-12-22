"""Native mobile display tests. The EGL test uses offscreen Mesa when present."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest

CC = shutil.which("cc") or shutil.which("gcc") or "cc"
TOOLS = Path(__file__).resolve().parent
CPP = TOOLS.parent / "app/src/main/cpp"


class Scene(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.dir = Path(temporary.name)

    def build(self, test, *extra):
        binary = self.dir / test
        subprocess.run([CC, "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", str(CPP),
                        str(TOOLS / (test + ".c")), *extra, "-o", str(binary), "-lm"], check=True)
        return binary

    def test_workers_wait_for_unity(self):
        subprocess.run([self.build("test_unity_start", CPP / "unity_start.c", "-pthread")], check=True)

    def test_shared_mobile_lighting(self):
        profile = self.dir / "display.conf"
        profile.write_text("hdr=on\nhdr_peak=950\nhdr_paper=260\nhdr_ui=210\nhdr_color=100\n"
                           "hdr_hue=-90\nhdr_warmth=-55\nhdr_contrast=125\nhdr_midtones=140\n"
                           "shadow_map=4096\nshadow_strength=120\nshadow_detail=25\n")
        off = self.dir / "off.conf"
        off.write_text("shadows=off\nshadow_map=4096\nshadow_strength=120\nshadow_detail=25\n"
                       "hdr=unknown\nhdr_color=999999999999\nhdr_hue=-181\n")
        subprocess.run([self.build("test_scene_lighting"), profile, off], check=True)

    @unittest.skipUnless(Path("/usr/include/EGL/egl.h").exists() and Path("/usr/include/GLES3/gl3.h").exists(),
                         "needs the EGL and GLES development packages")
    def test_gles_pixels_and_state(self):
        binary = self.build("test_scene_gles", CPP / "scene_gles.c", CPP / "scene_lighting.c", "-lEGL", "-lGLESv2")
        result = subprocess.run([binary], env={**os.environ, "EGL_PLATFORM": "surfaceless", "LIBGL_ALWAYS_SOFTWARE": "1"})
        if result.returncode == 77:
            self.skipTest("no surfaceless EGL driver")
        self.assertEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
