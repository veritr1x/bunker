#!/usr/bin/env python3
"""LunarTear.framework builds for an iPhone and for the iOS Simulator (simulator_smoke.sh). The simulator SDK has
no MetalFX: there the upscaler is left out (plain stretching, as on a device without MetalFX). Needs Xcode."""
import ast
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
BUILD = (ROOT / "ios/tools/build_framework.sh").read_text()


def sdk(name: str) -> Path | None:
    if platform.system() != "Darwin" or not shutil.which("xcrun"):
        return None
    found = subprocess.run(["xcrun", "--sdk", name, "--show-sdk-path"], capture_output=True, text=True)
    return Path(found.stdout.strip()) if found.returncode == 0 and found.stdout.strip() else None


def compiles(name: str, target: str) -> subprocess.CompletedProcess:
    path = sdk(name)
    return subprocess.run(["xcrun", "--sdk", name, "clang", "-fsyntax-only", "-fobjc-arc", "-isysroot", str(path), "-target", target,
                           "-Werror=implicit-function-declaration", "-I", str(ROOT / "android/app/src/main/cpp"),
                           str(ROOT / "ios/launcher/LunarUpscale.m"), str(ROOT / "ios/launcher/LunarScene.m"),
                           str(ROOT / "ios/launcher/LunarDisplay.m"), str(ROOT / "android/app/src/main/cpp/scene_lighting.c")],
                          capture_output=True, text=True)


class RealTimeBattles(unittest.TestCase):
    def check_player(self, name, target):
        # Xcode 27's libc++ emits a #warning for our iOS 14 deployment target.
        # Keep testing that target and fail on any other #warning.
        result = subprocess.run(["xcrun", "--sdk", name, "clang++", "-fsyntax-only", "-isysroot",
                                 str(sdk(name)), "-target", target, "-std=c++17", "-fno-exceptions",
                                 "-fno-rtti", "-Wall", "-Wextra", "-Werror", "-Wno-error=#warnings",
                                 str(ROOT / "android/app/src/main/cpp/real_time.cpp")],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        for line in result.stderr.splitlines():
            if "[-W#warnings]" in line:
                self.assertIn("/__configuration/availability.h:", line)
                self.assertIn("The selected platform is no longer supported by libc++.", line)

    @unittest.skipUnless(sdk("iphonesimulator"), "needs Xcode's simulator SDK")
    def test_simulator(self):
        self.check_player("iphonesimulator", "arm64-apple-ios14.0-simulator")

    @unittest.skipUnless(sdk("iphoneos"), "needs Xcode's iPhone SDK")
    def test_iphone(self):
        self.check_player("iphoneos", "arm64-apple-ios14.0")


def scene_shader():
    """Use the same three C strings, in the same order as newLibraryWithSource."""
    def part(path, name):
        initializer = (ROOT / path).read_text().split(f"static const char {name}[] =", 1)[1].split(";\n", 1)[0]
        return ast.literal_eval("(" + initializer + ")")

    source = "ios/launcher/LunarScene.m"
    return (part(source, "start") + part("android/app/src/main/cpp/scene_grade.h", "kSceneGrade")
            + part(source, "finish"))


class SceneShader(unittest.TestCase):
    def test_shader_contains_shared_grade(self):
        shader = scene_shader()
        self.assertIn("vertex Raster sceneTriangle(", shader)
        self.assertIn("fragment float4 sceneColor(", shader)
        self.assertIn("largest(linearLight.sample(", shader)
        self.assertIn("sceneGrade(rgb, delta, nearby, light,", shader)
        self.assertLess(shader.index("vec3 sceneGrade("), shader.index("float3 c = sceneGrade("))

    @unittest.skipUnless(sdk("iphoneos"), "needs Xcode's iPhone SDK")
    def test_iphone_metal(self):
        command = ["xcrun", "--sdk", "iphoneos", "metal"]
        # On Xcode 26 the Metal toolchain is an optional component. The
        # launcher itself uses Metal's on-device source compiler.
        probe = subprocess.run(command + ["-v"], capture_output=True, text=True)
        if probe.returncode and ("missing Metal Toolchain" in probe.stderr or
                                 'unable to find utility "metal"' in probe.stderr):
            self.skipTest("needs Xcode's Metal toolchain")
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "scene.metal"
            path.write_text(scene_shader())
            result = subprocess.run(command + ["-std=ios-metal2.3", "-c", str(path), "-o", str(path.with_suffix(".air"))],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)


class Upscaler(unittest.TestCase):
    @unittest.skipUnless(sdk("iphonesimulator"), "needs Xcode's simulator SDK")
    def test_builds_for_the_simulator(self):
        result = compiles("iphonesimulator", "arm64-apple-ios14.0-simulator")
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(sdk("iphoneos"), "needs Xcode's iPhone SDK")
    def test_builds_for_an_iphone(self):
        result = compiles("iphoneos", "arm64-apple-ios14.0")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_metalfx_is_linked_only_when_the_sdk_has_it(self):
        self.assertNotIn(" -weak_framework MetalFX ", BUILD.replace("$metalfx", ""))
        self.assertIn('[ -d "$sdk/System/Library/Frameworks/MetalFX.framework" ] && metalfx="-weak_framework MetalFX"', BUILD)
        self.assertIn("$metalfx", BUILD)


if __name__ == "__main__":
    unittest.main()
