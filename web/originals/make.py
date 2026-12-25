"""Make global.bin and jp.bin: what a complete game APK has and the parts from Google Play lack.

    python web/originals/make.py game.apk web/originals/global.bin

That is the manifest as it stands in the APK, the signature, and the manifest's line in the list of files.
../game-apk.js puts the complete APK together from them and the two parts.
"""

import struct
import sys
import zipfile
from pathlib import Path


def missing(path):
    """The bytes for one region, from its complete original APK."""
    with zipfile.ZipFile(path) as apk, Path(path).open("rb") as raw:
        files = apk.infolist()

        def end(info):
            raw.seek(info.header_offset + 26)
            return info.header_offset + 30 + sum(struct.unpack("<HH", raw.read(4))) + info.compress_size

        if files[0].filename != "AndroidManifest.xml" or files[0].header_offset:
            raise SystemExit("The manifest is not the first file: this is not the complete APK from Google Play")
        manifest, signature, line = end(files[0]), end(files[-1]), apk.start_dir
        raw.seek(0)
        data = raw.read(manifest)
        raw.seek(signature)
        return data + raw.read(line - signature + 46 + len(files[0].filename))


if __name__ == "__main__":
    Path(sys.argv[2]).write_bytes(missing(sys.argv[1]))
