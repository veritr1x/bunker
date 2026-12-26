"""apk_sign.py must produce APKs that apksigner accepts.

  test_apk_sign.py [--apk ANY.apk]

Rebuilds the given APK (default: the launcher's debug or unsigned release build) without its
signature, signs it with the public Bunker key and verifies it with apksigner
from the Android SDK. Needs pycryptodome.
"""

import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import apk_sign
import pytest
from assemble_apk import ApkWriter

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SDK = Path.home() / (
    "AppData/Local/Android/Sdk" if os.name == "nt" else "Library/Android/sdk" if sys.platform == "darwin" else "Android/Sdk"
)
SDK = Path(os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or DEFAULT_SDK)
APKSIGNER = SDK / "build-tools/36.0.0" / ("apksigner.bat" if os.name == "nt" else "apksigner")
OUTPUT = ROOT / "android/app/build/outputs/apk"
SOURCE = OUTPUT / "debug/app-debug.apk"
if not SOURCE.is_file():
    SOURCE = OUTPUT / "release/app-release-unsigned.apk"


def unsigned_copy(source, target):
    with zipfile.ZipFile(source) as apk, source.open("rb") as raw, target.open("wb") as out:
        writer = ApkWriter(out)
        for info in apk.infolist():
            if not re.search(r"^META-INF/.*\.(SF|RSA|DSA|EC|MF)$", info.filename):
                writer.copy(raw, info)
        writer.close()


@pytest.mark.skipif(not APKSIGNER.is_file() or not SOURCE.is_file(), reason="needs the built debug APK and Android SDK apksigner")
class TestSign:
    def test_signed_apk_verifies_with_bunker_key(self):
        with tempfile.TemporaryDirectory() as work:
            apk = Path(work) / "test.apk"
            unsigned_copy(SOURCE, apk)
            assert self.verify(apk).returncode != 0
            digest = apk_sign.sign(apk)
            result = self.verify(apk)
            assert result.returncode == 0, result.stdout
            assert "Verified using v2 scheme (APK Signature Scheme v2): true" in result.stdout
            assert digest in result.stdout
            with zipfile.ZipFile(apk) as signed:
                assert signed.testzip() is None

    def test_refuses_to_sign_twice(self):
        with tempfile.TemporaryDirectory() as work:
            apk = Path(work) / "test.apk"
            unsigned_copy(SOURCE, apk)
            apk_sign.sign(apk)
            with pytest.raises(RuntimeError, match="already signed"):
                apk_sign.sign(apk)

    def test_signing_while_writing_matches_signing_the_file(self):
        # The browser build signs the APK as it streams to the page, never holding it as a file.
        with tempfile.TemporaryDirectory() as work:
            apk = Path(work) / "test.apk"
            unsigned_copy(SOURCE, apk)
            apk_sign.sign(apk)

            class Sink:
                def __init__(self):
                    self.parts = []

                def write(self, data):
                    self.parts.append(bytes(data))

            sink = Sink()
            with zipfile.ZipFile(SOURCE) as source, SOURCE.open("rb") as raw:
                writer = ApkWriter(apk_sign.StreamSigner(sink))
                for info in source.infolist():
                    if not re.search(r"^META-INF/.*\.(SF|RSA|DSA|EC|MF)$", info.filename):
                        writer.copy(raw, info)
                writer.close()
            streamed = b"".join(sink.parts)
            assert streamed == apk.read_bytes()

    def verify(self, apk):
        return subprocess.run(  # noqa: S603 - fixed argv of the Android SDK tool
            [str(APKSIGNER), "verify", "-v", "--print-certs", str(apk)],
            capture_output=True,
            text=True,
            check=False,
        )
