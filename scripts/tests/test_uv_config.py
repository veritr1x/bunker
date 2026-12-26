"""Smoke checks for the uv development environment, lock file and runners."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import unit_tests

ROOT = Path(__file__).resolve().parents[2]


def _load_toml(path: Path) -> dict:
    return tomllib.loads(path.read_text(encoding="utf-8"))


class TestUvConfig:
    def test_pyproject_declares_the_uv_dev_group(self):
        data = _load_toml(ROOT / "pyproject.toml")
        assert "default-groups" not in data["tool"]["uv"]
        assert data["tool"]["uv"]["constraint-dependencies"] == ["markupsafe==3.0.3"]
        assert set(data["project"]["dependencies"]) == {
            "fastapi==0.115.14",
            "pydantic==1.10.22",
            "uvicorn==0.34.3",
            "jinja2==3.1.6",
            "python-multipart==0.0.20",
            "pycryptodome==3.21.0",
            "msgpack==1.1.1",
            "lz4==4.3.2",
        }
        groups = data["dependency-groups"]
        names = {"build", "notices", "test", "lint"}
        assert set(groups) == names | {"dev"}
        assert [entry.get("include-group") for entry in groups["dev"]] == ["build", "notices", "test", "lint"]
        for name in names:
            assert all(isinstance(entry, str) for entry in groups[name]), name
        assert set(groups["build"]) == {"pycryptodome==3.21.0", "msgpack==1.1.1", "lz4==4.3.2", "fonttools==4.56.0"}
        assert set(groups["lint"]) == {"mypy==2.4.1", "ruff==0.17.7"}
        assert set(groups["test"]) == {
            "playwright==1.64.1",
            "httpx==0.28.1",
            "numpy==2.4.6",
            "opencv-python==5.1.0.95",
            "pytest==9.2.0",
            "pytest-asyncio==1.5.0",
            "pytest-cov==7.1.0",
            "pytest-randomly==5.1.0",
            "pytest-timeout==2.4.0",
            "pytest-xdist==3.9.0",
            "diff-cover==12.0.0",
        }
        assert "html5lib==1.1" in groups["notices"]

    def test_pytest_runner_configuration(self):
        options = _load_toml(ROOT / "pyproject.toml")["tool"]["pytest"]["ini_options"]
        assert options["addopts"] == ["-ra", "--strict-markers", "--durations=20"]
        assert options["asyncio_mode"] == "auto"
        assert options["asyncio_default_fixture_loop_scope"] == "function"
        assert options["asyncio_default_test_loop_scope"] == "function"
        assert options["timeout"] == 120
        runner = (ROOT / "scripts/unit_tests.py").read_text(encoding="utf-8")
        assert '"-m", "pytest"' in runner
        assert '"--dist", "loadfile"' in runner

    def test_uv_lock_covers_all_development_groups(self):
        project = _load_toml(ROOT / "pyproject.toml")
        lock = _load_toml(ROOT / "uv.lock")
        assert project["project"]["dynamic"] == ["version"]
        assert "version" not in project["project"]
        assert project["tool"]["setuptools"]["packages"] == []
        assert project["tool"]["setuptools"]["dynamic"]["version"] == {"file": "VERSION"}
        assert project["project"]["requires-python"] == ">=3.11"
        assert lock["requires-python"] == ">=3.11"
        assert (ROOT / ".python-version").read_text(encoding="utf-8").strip() == "3.11.18"
        packages = {package["name"]: package for package in lock["package"]}
        assert "version" not in packages["bunker"]
        assert "default-groups" not in packages["bunker"]
        assert {entry["name"] for entry in packages["bunker"]["dependencies"]} == {
            "fastapi",
            "pydantic",
            "uvicorn",
            "jinja2",
            "python-multipart",
            "pycryptodome",
            "msgpack",
            "lz4",
        }
        assert {"dev", "build", "notices", "test", "lint"} <= set(packages["bunker"]["dev-dependencies"])
        assert {
            "ruff",
            "mypy",
            "html5lib",
            "playwright",
            "fastapi",
            "pycryptodome",
            "pillow",
            "pytest",
            "pytest-asyncio",
            "pytest-cov",
            "pytest-randomly",
            "pytest-timeout",
            "pytest-xdist",
            "diff-cover",
        } <= packages.keys()
        assert packages["markupsafe"]["version"] == "3.0.3"

    def test_embedded_builds_export_runtime_requirements_from_uv(self):
        assert not (ROOT / "ios/python/requirements.txt").exists()
        native = json.loads((ROOT / "ios/python/native.json").read_text(encoding="utf-8"))
        assert set(native) == {"python"}
        project = _load_toml(ROOT / "pyproject.toml")
        msgpack = next(dep for dep in project["project"]["dependencies"] if dep.startswith("msgpack=="))
        version = msgpack.split("==", 1)[1]
        assert (ROOT / "android/vendor/wheels" / f"msgpack-{version}-py3-none-any.whl").is_file()
        gradle = (ROOT / "android/app/build.gradle").read_text(encoding="utf-8")
        assert "'uv', 'export', '--locked'" in gradle
        assert "embeddedMsgpackVersion" in gradle
        for package in ("fastapi", "pydantic", "uvicorn", "jinja2", "python-multipart", "pycryptodome", "lz4", "msgpack"):
            assert f"install '{package}==" not in gradle
        build_python = (ROOT / "ios/tools/build_python.py").read_text(encoding="utf-8")
        assert "runtime_requirements" in build_python
        assert '"export"' in build_python
        assert '"--locked"' in build_python
        assert "ios/python/requirements.txt" not in build_python

    def test_unit_test_suite_lists_existing_files(self):
        groups = (
            ("scripts/tests", ("test_shared_mods", *unit_tests.SCRIPTS_SUITE)),
            (
                "android/tests",
                (*unit_tests.ANDROID_SUITE, *unit_tests.ANDROID_BROWSER, "test_archive_launcher", "test_pod_static"),
            ),
            ("ios/tools", unit_tests.IOS_SUITE),
            ("web", ("test_build_site",)),
        )
        for directory, names in groups:
            for name in names:
                assert (ROOT / directory / f"{name}.py").is_file(), f"{directory}/{name}.py"
        assert "test_uv_config" in unit_tests.SCRIPTS_SUITE
        assert "test_android_auto_deploy" in unit_tests.ANDROID_SUITE
        assert "test_ios_auto_deploy" in unit_tests.IOS_SUITE
        assert "test_daily_sets" in unit_tests.ANDROID_SUITE
        assert "test_mission_windows" in unit_tests.ANDROID_SUITE

    def test_pyproject_holds_the_static_check_profiles(self):
        data = _load_toml(ROOT / "pyproject.toml")
        ignores = data["tool"]["ruff"]["lint"]["per-file-ignores"]
        assert set(ignores) == {"**/*test*.py"}
        assert {"D103", "E402", "PT009", "PT018", "PT028", "S101", "SLF001"} <= set(ignores["**/*test*.py"])
        overrides = data["tool"]["mypy"]["overrides"]
        assert any("pod_static" in override.get("module", []) and override.get("disallow_any_explicit") for override in overrides)
        optional = next(override for override in overrides if override.get("ignore_missing_imports"))
        assert {
            "lunar_base",
            "lunar_base.*",
            "tools",
            "tools.*",
            "patcher",
            "patcher.*",
            "bunker_tools",
            "bunker_tools.*",
        } <= set(optional.get("module", []))
        for old in ("mypy-strict.toml", "ruff-strict.toml", "ruff-tests.toml"):
            assert not (ROOT / old).exists()

    def test_envrc_uses_direnvs_uv_layout_and_loads_local_env(self):
        lines = (ROOT / ".envrc").read_text(encoding="utf-8").splitlines()
        code = [line for line in lines if line.strip() and not line.lstrip().startswith("#")]
        assert code == [
            "dotenv_if_exists .env",
            "source_env_if_exists .envrc.local",
            "layout uv",
        ]
        assert any("layout_uv()" in line for line in lines)
        assert any("direnv/direnvrc" in line for line in lines)
