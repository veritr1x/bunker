"""An update is built by the release's own updater, from its Python bundle.

So a fix to the updater reaches the update that brings it (ios_runtime.build_ipa_update).
"""

import ctypes
import hashlib
import sys
import zipfile
from pathlib import Path

import bunker_ios_update
import pytest
import text_buffer

# The bundled updater's own import of a game fix happens as it builds, like the real one (unity_sites).
RELEASE_UPDATER = """
def build_ipa(app_dir, framework_zip, python_zip, sha_framework, sha_python, output_ipa, reporter, notices_zip=None, sha_notices=None):
    import text_buffer
    return "release:" + text_buffer.MARK
"""


def bundle(path, updater=RELEASE_UPDATER, fixes=True):
    with zipfile.ZipFile(path, "w") as z:
        if updater is not None:
            z.writestr("python/app/bunker_ios_update.py", updater)
        if fixes:
            for name in ("gimmick_capacity", "guerrilla_unlock", "remain_days", "scroll_snap", "ios_regions", "ios_region_map"):
                z.writestr(f"python/app/{name}.py", "SITES = []\n")
            z.writestr("python/app/text_buffer.py", "SITES = []\nMARK = 'release fixes'\n")
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class _FakeFunction:
    argtypes = None
    restype = None


class _FakeProcess:
    def __getattr__(self, name: str) -> _FakeFunction:
        function = _FakeFunction()
        setattr(self, name, function)
        return function


class TestReleaseUpdater:
    @pytest.fixture(autouse=True)
    def _runtime(self, tmp_path, monkeypatch):
        # Only stub the launcher's symbols. Dependencies cache native libraries
        # during import, and subsequent tests need the real implementations.
        cdll = ctypes.CDLL

        def load_library(name, *args, **kwargs):
            if name is None:
                return _FakeProcess()
            return cdll(name, *args, **kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(ctypes, "CDLL", load_library)
            import ios_runtime  # noqa: PLC0415 - imported after patching ctypes.CDLL

        self.runtime = ios_runtime
        self.reports = []
        monkeypatch.setattr(ios_runtime, "_report", self.reports.append)
        self.installed = (bunker_ios_update, text_buffer)
        monkeypatch.setattr(bunker_ios_update, "build_ipa", lambda *args: "installed")
        self.dir = tmp_path

    def build(self, zip_path, sha):
        return self.runtime.build_ipa_update("app", "framework.zip", str(zip_path), "f", sha, "out.ipa")

    def check_installed_modules_back(self):
        assert sys.modules["bunker_ios_update"] is self.installed[0]
        assert sys.modules["text_buffer"] is self.installed[1]
        assert not any(path.startswith(str(self.dir)) for path in sys.path)

    def test_the_release_updater_builds_with_the_release_fixes(self):
        path = self.dir / "python.zip"
        assert self.build(path, bundle(path)) == "release:release fixes"
        assert self.reports[-1] == "Building with the new version's updater…"
        self.check_installed_modules_back()

    def test_a_bundle_that_is_not_the_release_runs_nothing_from_it(self):
        path = self.dir / "python.zip"
        bundle(path)
        assert self.build(path, "0" * 64) == "installed"
        assert self.reports[-1] == "Building with this app's updater…"
        self.check_installed_modules_back()

    def test_a_release_without_its_updater_uses_the_installed_one(self):
        path = self.dir / "python.zip"
        assert self.build(path, bundle(path, updater=None)) == "installed"
        self.check_installed_modules_back()

    def test_an_updater_that_does_not_load_falls_back(self):
        path = self.dir / "python.zip"
        assert self.build(path, bundle(path, updater="raise ImportError('broken')\n")) == "installed"
        self.check_installed_modules_back()
