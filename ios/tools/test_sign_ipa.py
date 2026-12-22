"""sign_ipa on a tiny IPA; codesign itself is replaced, so no certificate is needed."""

import io
import os
import plistlib
import sys
import zipfile
from contextlib import ExitStack
from pathlib import Path

import pytest
import sign_ipa

APP = "Payload/NieR.app/"


class TestSign:
    @pytest.fixture(autouse=True)
    def _signed_ipa(self, tmp_path, monkeypatch):
        self.root = tmp_path
        self.ipa = self.root / "bunker.ipa"
        info = {"CFBundleIdentifier": "com.square-enix.NieRSPww", "CFBundleExecutable": "NieR", "LunarPortOffset": 30000}
        with zipfile.ZipFile(self.ipa, "w") as z:
            for name, data, mode in (
                (APP + "Info.plist", plistlib.dumps(info), 0o100644),
                (APP + "NieR", b"executable", 0o100755),
                (APP + "Data/level.bin", b"data", 0o100644),
            ):
                entry = zipfile.ZipInfo(name)
                entry.external_attr = mode << 16
                z.writestr(entry, data)
        self.signed = []
        monkeypatch.setattr(
            sign_ipa, "sign", lambda app, identity, profile, work: self.signed.append((app.name, identity, Path(profile).name))
        )
        with ExitStack() as stack:
            self._stack = stack
            yield

    def run_tool(self, *extra):
        sign_ipa.main(
            ["--sign-identity", "Apple Development: Me (TEAM)", "--profile", str(self.root / "team.mobileprovision"), *extra, str(self.ipa)]
        )

    def info(self, path):
        archive = self._stack.enter_context(zipfile.ZipFile(path))
        return plistlib.loads(archive.read(APP + "Info.plist")), archive

    def test_signs_with_a_new_bundle_id_and_keeps_everything_else(self, warn_partial_windows):
        self.run_tool("--bundle-id", "org.example.nier", "--output", str(self.root / "out.ipa"))
        assert self.signed == [("NieR.app", "Apple Development: Me (TEAM)", "team.mobileprovision")]
        info, archive = self.info(self.root / "out.ipa")
        assert info["CFBundleIdentifier"] == "org.example.nier"
        assert info["LunarPortOffset"] == 30000  # The builder's settings stay.
        # Windows chmod/stat cannot represent POSIX execute bits; the mode round-trip is POSIX-only.
        if os.name != "nt":
            assert archive.getinfo(APP + "NieR").external_attr >> 16 & 0o777 == 0o755
        else:
            warn_partial_windows("skipped the POSIX executable-bit check on the signed IPA")
        assert archive.read(APP + "Data/level.bin") == b"data"

    def test_keeps_the_bundle_id_and_names_the_output_after_the_input(self):
        self.run_tool()
        info, _ = self.info(self.root / "bunker-signed.ipa")
        assert info["CFBundleIdentifier"] == "com.square-enix.NieRSPww"

    def test_needs_an_identity_and_a_profile(self, monkeypatch):
        monkeypatch.setattr(sys, "stderr", io.StringIO())
        with pytest.raises(SystemExit):
            sign_ipa.main([str(self.ipa)])
