"""Made-up downloads of the game for the tests of web/game-apk.js and game_apk.py: complete, split, damaged and others."""

import io
import struct
import zipfile
import zlib

from game_apk import CODE, DATA


def google_apk(files, signature=b""):
    """An APK as Google Play lays it out: uncompressed files start at a multiple of 4 bytes, libraries at one of 4096."""
    out, listing = bytearray(), bytearray()
    for file, data, stored in files:
        name, deflate = file.encode(), zlib.compressobj(9, zlib.DEFLATED, -15)
        packed = data if stored else deflate.compress(data) + deflate.flush()
        head = struct.pack("<HHHHHIIIH", 0, 0x800, 0 if stored else 8, 0x2821, 0x0221, zlib.crc32(data), len(packed), len(data), len(name))
        padding = -(len(out) + 30 + len(name)) % (4096 if name.endswith(b".so") else 4) if stored else 0
        listing += b"PK\1\2\0\0" + head + struct.pack("<HHHHII", 0, 0, 0, 0, 0, len(out)) + name
        out += b"PK\3\4" + head + struct.pack("<H", padding) + name + bytes(padding) + packed
    out += signature
    return bytes(out + listing + struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, len(files), len(files), len(listing), len(out), 0))


BEFORE = [
    ("META-INF/a.version", b"1.0", True),
    (DATA, b"metadata" * 900, False),
    ("classes.dex", b"dex" * 501, True),
    ("kotlin/k.bin", b"k" * 77, True),
]
LIBRARIES = [(CODE, b"il2cpp" * 3000, True), ("lib/arm64-v8a/libunity.so", b"unity" * 1111, True)]
AFTER = [("res/icon.png", b"icon" * 333, True), ("resources.arsc", b"arsc" * 2001, True), ("stamp-cert-sha256", b"stamp", False)]
COMPLETE = google_apk([("AndroidManifest.xml", b"<manifest/>" * 9, False), *BEFORE, *LIBRARIES, *AFTER], b"signature of the complete APK")
BASE = google_apk([("AndroidManifest.xml", b"<manifest requiredSplitTypes/>" * 40, False), *BEFORE, *AFTER], b"signature of the base part")
ARM64 = google_apk(
    [("AndroidManifest.xml", b"<manifest split/>", False), *LIBRARIES, ("META-INF/MANIFEST.MF", b"MF", False)],
    b"signature of the arm64 part",
)
OTHER = google_apk([("AndroidManifest.xml", b"<manifest split/>", False), (CODE, b"another version", True)])
# What the two parts lack, as in web/originals: the manifest, the signature and the manifest's line in the list of files.
MISSING = google_apk([("AndroidManifest.xml", b"<manifest/>" * 9, False)], b"signature of the complete APK")[:-22]


class OneWay(bytearray):
    """Only written to, never moved back: the ZIP then notes each file's size behind it, as in the .apkm downloads."""

    def write(self, data):
        self += data
        return len(data)

    def flush(self):
        pass

    def getvalue(self):
        return bytes(self)


def container(method, **apks):
    out = OneWay() if method == zipfile.ZIP_DEFLATED else io.BytesIO()
    with zipfile.ZipFile(out, "w", method) as z:
        z.writestr("info.json", "{}")
        for name, data in apks.items():
            z.writestr(name.replace("__", "/") + ".apk", data)
    return out.getvalue()


APKM = container(zipfile.ZIP_DEFLATED, base=BASE, split_config_arm64_v8a=ARM64)
CHOSEN = {
    "the complete APK": [COMPLETE],
    "both parts": [BASE, ARM64],
    "both parts the other way round": [ARM64, BASE],
    "an .apkm": [APKM],
    "an .xapk": [container(zipfile.ZIP_STORED, config_arm64_v8a=ARM64, com_game=BASE)],
    "an .apks with more variants": [
        container(
            zipfile.ZIP_STORED,
            splits__base_en=google_apk([("AndroidManifest.xml", b"<manifest split/>", False)]),
            splits__base_master=BASE,
            splits__base_master_2=BASE,
            splits__base_arm64_v8a=ARM64,
        )
    ],
    "an archive with the complete APK": [container(zipfile.ZIP_DEFLATED, game=COMPLETE)],
    "only the arm64 part": [ARM64],
    "only the base part": [BASE],
    "an .apkm without the arm64 part": [container(zipfile.ZIP_DEFLATED, base=BASE)],
    "parts of two versions": [BASE, OTHER],
    "a part cut short": [BASE[:-200], ARM64],
    "an .apkm cut short": [APKM[:-200]],
    "an .apkm with a part of the wrong size": [APKM.replace(struct.pack("<I", len(BASE)), struct.pack("<I", len(BASE) + 1))],
    "another APK": [google_apk([("AndroidManifest.xml", b"<manifest/>", False)])],
    "another file": [b"master data" * 99],
}
