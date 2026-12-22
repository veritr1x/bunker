"""The streaming IPA writer the browser build uses, on small generated archives."""

import importlib.util
import io
import os
import plistlib
import shutil
import sys
import zipfile
from pathlib import Path

import ipa_stream
import pytest

APP = "Payload/Game.app/"
UPSTREAM = Path(__file__).resolve().parents[2] / "upstream/lunar-scripts/ios/patch_ipa.py"


class Sink:
    """Accepts writes only: the browser hands the IPA to the page as it is written."""

    def __init__(self):
        self.parts = []

    def write(self, data):
        self.parts.append(bytes(data))
        return len(data)

    def bytes(self):
        return b"".join(self.parts)


def entry(archive, name, data, mode=0o100644, method=zipfile.ZIP_DEFLATED):
    info = zipfile.ZipInfo(name, (2024, 4, 4, 9, 43, 0))
    info.external_attr = mode << 16
    info.compress_type = method
    archive.writestr(info, data)


class TestStream:
    @pytest.fixture(autouse=True)
    def _source_ipa(self, tmp_path):
        self.root = tmp_path
        self.source = self.root / "game.ipa"
        info = plistlib.dumps({"CFBundleExecutable": "Game", "CFBundleIdentifier": "game"})
        with zipfile.ZipFile(self.source, "w") as z:
            z.writestr(zipfile.ZipInfo(APP), b"")  # a folder entry
            entry(z, APP + "Info.plist", info)
            entry(z, APP + "Game", b"\xcf\xfa\xed\xfe executable", 0o100755)
            entry(z, APP + "Data/level.bin", os.urandom(5000), method=zipfile.ZIP_STORED)
            entry(z, APP + "Data/globalgamemanagers", b"settings")
            entry(z, APP + "Data/resources.assets", b"fonts and more")
            entry(z, APP + "Frameworks/UnityFramework.framework/UnityFramework", b"unity" * 1000)
            entry(z, APP + "Frameworks/Other.framework/_CodeSignature/CodeResources", b"kept")
            entry(z, APP + "SC_Info/Game.sinf", b"store encryption")
            entry(z, APP + "_CodeSignature/CodeResources", b"publisher signature")
            entry(z, APP + "embedded.mobileprovision", b"publisher profile")

    def test_extracts_only_the_files_the_patches_change(self, warn_partial_windows):
        dest = self.root / "edit"
        ipa_stream.extract_for_patching(self.source, dest)
        found = sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file())
        assert found == sorted(
            APP + n
            for n in (
                "Info.plist",
                "Game",
                "Data/globalgamemanagers",
                "Data/resources.assets",
                "Frameworks/UnityFramework.framework/UnityFramework",
            )
        )
        # Windows cannot represent POSIX execute bits on disk.
        if os.name != "nt":
            assert (dest / APP / "Game").stat().st_mode & 0o777 == 0o755
        else:
            warn_partial_windows("skipped the POSIX executable-bit check on the extracted executable")

    def test_writes_edited_files_new_files_and_copies_the_rest(self, warn_partial_windows):
        edit = self.root / "edit"
        ipa_stream.extract_for_patching(self.source, edit)
        (edit / APP / "Data/globalgamemanagers").write_bytes(b"settings, analytics off")
        added = edit / APP / "Frameworks/LunarTear.framework/LunarTear"
        added.parent.mkdir(parents=True)
        added.write_bytes(b"launcher" * 3000)
        added.chmod(0o755)
        (edit / APP / "notices.zip").write_bytes(b"notices")
        sink = Sink()
        ipa_stream.write_ipa(self.source, edit, sink)
        output = self.root / "out.ipa"
        output.write_bytes(sink.bytes())
        with zipfile.ZipFile(self.source) as before, zipfile.ZipFile(output) as after:
            assert after.testzip() is None
            names = set(after.namelist())
            assert names == {
                APP + n
                for n in (
                    "Info.plist",
                    "Game",
                    "Data/level.bin",
                    "Data/globalgamemanagers",
                    "Data/resources.assets",
                    "Frameworks/UnityFramework.framework/UnityFramework",
                    "Frameworks/Other.framework/_CodeSignature/CodeResources",
                    "Frameworks/LunarTear.framework/LunarTear",
                    "notices.zip",
                )
            }
            assert after.read(APP + "Data/globalgamemanagers") == b"settings, analytics off"
            assert after.read(APP + "Frameworks/LunarTear.framework/LunarTear") == b"launcher" * 3000
            for unchanged in ("Data/level.bin", "Frameworks/Other.framework/_CodeSignature/CodeResources", "Game"):
                assert after.read(APP + unchanged) == before.read(APP + unchanged)
            # Unchanged entries keep their compression; the executable keeps its mode.
            assert after.getinfo(APP + "Data/level.bin").compress_type == zipfile.ZIP_STORED
            assert after.getinfo(APP + "Game").external_attr >> 16 == 0o100755
            # Windows lstat() lacks the POSIX execute bits used for new zip entries.
            if os.name != "nt":
                assert after.getinfo(APP + "Frameworks/LunarTear.framework/LunarTear").external_attr >> 16 == 0o100755
            else:
                warn_partial_windows("skipped the POSIX executable-bit check on the newly added LunarTear")

    def test_an_ipa_without_one_app_is_refused(self):
        with zipfile.ZipFile(self.source, "w") as z:
            entry(z, "Payload/A.app/Info.plist", b"")
            entry(z, "Payload/B.app/Info.plist", b"")
        with pytest.raises(RuntimeError):
            ipa_stream.extract_for_patching(self.source, self.root / "edit")


class TestUpstreamPatcher:
    """The browser build runs lunar-scripts' ios/patch_ipa.py with its unpack and repack
    swapped for ipa_stream's (web/webbuild.py). This fails if a new upstream version stops
    going through them, which would unpack the whole game in memory again."""

    def test_the_patcher_patches_only_the_files_it_takes_out(self, tmp_path, monkeypatch):
        if not UPSTREAM.is_file():
            pytest.skip("needs the lunar-scripts submodule")
        spec = importlib.util.spec_from_file_location("patch_ipa_under_test", UPSTREAM)
        patcher = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(patcher)
        root = tmp_path
        app = "Payload/NieR.app/"
        source = root / "game.ipa"
        with zipfile.ZipFile(source, "w") as z:
            entry(z, app + "Info.plist", plistlib.dumps({"CFBundleExecutable": "NieR"}))
            entry(z, app + "NieR", b"executable", 0o100755)
            entry(z, app + "Data/Managed/Metadata/global-metadata.dat", b"metadata")
            entry(z, app + "Data/resources.assets", b"fonts")
            entry(z, app + "Frameworks/UnityFramework.framework/UnityFramework", b"unity")
            entry(z, app + "Data/Raw/level.bundle", b"not patched" * 100)
        patched = []
        stubs = {
            name: (lambda *args, name=name: patched.append((name, Path(args[0]).name)) or 0)
            for name in ("patch_metadata_strings", "patch_info_plist", "patch_facebook_frameworks", "patch_unity_framework")
        }
        monkeypatch.setattr(patcher, "unpack_ipa", ipa_stream.extract_for_patching)
        monkeypatch.setattr(patcher, "repack_ipa", shutil.move)
        for name, stub in stubs.items():
            assert hasattr(patcher, name), f"upstream has no {name}"
            monkeypatch.setattr(patcher, name, stub)
        edited = root / "edited"
        argv = [
            "patch_ipa",
            str(source),
            "--grpc-addr",
            "127.0.0.1:8003",
            "--http-addr",
            "127.0.0.1:8080",
            "--auth-host",
            "127.0.0.1:3000",
            "-o",
            str(edited),
        ]
        monkeypatch.setattr(sys, "argv", argv)
        monkeypatch.setattr(sys, "stdout", io.StringIO())
        patcher.main()
        assert sorted(name for name, _ in patched) == sorted(stubs)
        assert dict(patched)["patch_unity_framework"] == "UnityFramework"
        kept = sorted(p.relative_to(edited).as_posix() for p in edited.rglob("*") if p.is_file())
        assert kept == sorted(
            app + n
            for n in (
                "Info.plist",
                "NieR",
                "Data/Managed/Metadata/global-metadata.dat",
                "Data/resources.assets",
                "Frameworks/UnityFramework.framework/UnityFramework",
            )
        )
