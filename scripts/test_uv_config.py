"""Smoke checks for the uv development environment, lock file and runners."""

from __future__ import annotations

import json
import tomllib
import unittest
from pathlib import Path

import unit_tests

ROOT = Path(__file__).resolve().parents[1]


def _load_toml(path: Path) -> dict:
    return tomllib.loads(path.read_text(encoding="utf-8"))


class UvConfig(unittest.TestCase):
    def test_pyproject_declares_the_uv_dev_group(self):
        data = _load_toml(ROOT / "pyproject.toml")
        self.assertNotIn("default-groups", data["tool"]["uv"])
        self.assertEqual(data["tool"]["uv"]["constraint-dependencies"], ["markupsafe==3.0.3"])
        self.assertEqual(
            set(data["project"]["dependencies"]),
            {
                "fastapi==0.115.14",
                "pydantic==1.10.22",
                "uvicorn==0.34.3",
                "jinja2==3.1.6",
                "python-multipart==0.0.20",
                "pycryptodome==3.21.0",
                "msgpack==1.1.1",
                "lz4==4.3.2",
            },
        )
        groups = data["dependency-groups"]
        names = {"build", "notices", "test", "lint"}
        self.assertEqual(set(groups), names | {"dev"})
        self.assertEqual([entry.get("include-group") for entry in groups["dev"]], ["build", "notices", "test", "lint"])
        for name in names:
            self.assertTrue(all(isinstance(entry, str) for entry in groups[name]), name)
        self.assertEqual(set(groups["build"]), {"pycryptodome==3.21.0", "msgpack==1.1.1", "lz4==4.3.2", "fonttools==4.56.0"})
        self.assertEqual(set(groups["lint"]), {"mypy==2.4.1", "ruff==0.17.7"})
        self.assertEqual(set(groups["test"]), {"playwright==1.64.1", "httpx==0.28.1", "numpy==2.4.6", "opencv-python==5.1.0.95"})
        self.assertIn("html5lib==1.1", groups["notices"])

    def test_uv_lock_covers_all_development_groups(self):
        project = _load_toml(ROOT / "pyproject.toml")
        lock = _load_toml(ROOT / "uv.lock")
        self.assertEqual(project["project"]["dynamic"], ["version"])
        self.assertNotIn("version", project["project"])
        self.assertEqual(project["tool"]["setuptools"]["packages"], [])
        self.assertEqual(project["tool"]["setuptools"]["dynamic"]["version"], {"file": "VERSION"})
        self.assertEqual(project["project"]["requires-python"], ">=3.11")
        self.assertEqual(lock["requires-python"], ">=3.11")
        self.assertEqual((ROOT / ".python-version").read_text(encoding="utf-8").strip(), "3.11.18")
        packages = {package["name"]: package for package in lock["package"]}
        self.assertNotIn("version", packages["bunker"])
        self.assertNotIn("default-groups", packages["bunker"])
        self.assertEqual(
            {entry["name"] for entry in packages["bunker"]["dependencies"]},
            {"fastapi", "pydantic", "uvicorn", "jinja2", "python-multipart", "pycryptodome", "msgpack", "lz4"},
        )
        self.assertTrue({"dev", "build", "notices", "test", "lint"} <= set(packages["bunker"]["dev-dependencies"]))
        self.assertTrue(
            {"ruff", "mypy", "html5lib", "playwright", "fastapi", "pycryptodome", "pillow"} <= packages.keys()
        )
        self.assertEqual(packages["markupsafe"]["version"], "3.0.3")
        self.assertNotIn("pytest", packages)


    def test_embedded_builds_export_runtime_requirements_from_uv(self):
        self.assertFalse((ROOT / "ios/python/requirements.txt").exists())
        native = json.loads((ROOT / "ios/python/native.json").read_text(encoding="utf-8"))
        self.assertEqual(set(native), {"python"})
        project = _load_toml(ROOT / "pyproject.toml")
        msgpack = next(dep for dep in project["project"]["dependencies"] if dep.startswith("msgpack=="))
        version = msgpack.split("==", 1)[1]
        self.assertTrue((ROOT / "android/vendor/wheels" / f"msgpack-{version}-py3-none-any.whl").is_file())
        gradle = (ROOT / "android/app/build.gradle").read_text(encoding="utf-8")
        self.assertIn("'uv', 'export', '--locked'", gradle)
        self.assertIn("embeddedMsgpackVersion", gradle)
        for package in ("fastapi", "pydantic", "uvicorn", "jinja2", "python-multipart", "pycryptodome", "lz4", "msgpack"):
            self.assertNotIn(f"install '{package}==", gradle)
        build_python = (ROOT / "ios/tools/build_python.py").read_text(encoding="utf-8")
        self.assertIn("runtime_requirements", build_python)
        self.assertIn('"export"', build_python)
        self.assertIn('"--locked"', build_python)
        self.assertNotIn("ios/python/requirements.txt", build_python)

    def test_unit_test_suite_lists_existing_files(self):
        groups = (
            ("scripts", ("test_shared_mods", *unit_tests.SCRIPTS_SUITE)),
            (
                "android/tools",
                (*unit_tests.ANDROID_SUITE, *unit_tests.ANDROID_BROWSER, "test_archive_launcher", "test_pod_static"),
            ),
            ("ios/tools", unit_tests.IOS_SUITE),
            ("web", ("test_build_site",)),
        )
        for directory, names in groups:
            for name in names:
                self.assertTrue((ROOT / directory / f"{name}.py").is_file(), f"{directory}/{name}.py")
        self.assertIn("test_uv_config", unit_tests.SCRIPTS_SUITE)

    def test_pyproject_holds_the_static_check_profiles(self):
        data = _load_toml(ROOT / "pyproject.toml")
        ignores = data["tool"]["ruff"]["lint"]["per-file-ignores"]
        self.assertTrue({"android/app/src/main/python/**", "**/*test*.py"} <= ignores.keys())
        overrides = data["tool"]["mypy"]["overrides"]
        self.assertTrue(
            any("pod_static" in override.get("module", []) and override.get("disallow_any_explicit") for override in overrides)
        )
        optional = next(override for override in overrides if override.get("ignore_missing_imports"))
        self.assertTrue(
            {
                "web",
                "web.*",
                "tools",
                "tools.*",
                "patcher",
                "patcher.*",
                "bunker_tools",
                "bunker_tools.*",
            }
            <= set(optional.get("module", []))
        )
        for old in ("mypy-strict.toml", "ruff-strict.toml", "ruff-tests.toml"):
            self.assertFalse((ROOT / old).exists())

    def test_envrc_uses_direnvs_uv_layout_and_loads_local_env(self):
        lines = (ROOT / ".envrc").read_text(encoding="utf-8").splitlines()
        code = [line for line in lines if line.strip() and not line.lstrip().startswith("#")]
        self.assertEqual(
            code,
            [
                "dotenv_if_exists .env",
                "source_env_if_exists .envrc.local",
                "layout uv",
            ],
        )
        self.assertTrue(any("layout_uv()" in line for line in lines))
        self.assertTrue(any("direnv/direnvrc" in line for line in lines))


if __name__ == "__main__":
    unittest.main()
