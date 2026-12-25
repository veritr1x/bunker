"""The complete game APK from a split download: an .apkm, .xapk or .apks file, or its two .apk files in one folder.

The two parts (base.apk and the one with arm64_v8a in its name) hold every file of the original APK, packed the same
way, except its manifest and its signature. Those are in Bunker's web/originals, so the original APK comes out byte for
byte. Bunker's web/game-apk.js does the same in a browser.

Bunker (android/tools) and re[in]comp (build) have the same copy of this file.
"""

import contextlib
import shutil
import struct
import tempfile
import zlib
from pathlib import Path
from zipfile import ZIP_STORED, BadZipFile, ZipFile

MANIFEST = "AndroidManifest.xml"
DATA, CODE = "assets/bin/Data/Managed/Metadata/global-metadata.dat", "lib/arm64-v8a/libil2cpp.so"
# The CRC-32 of those two files in 3.7.1.
REGIONS = {"global": (0xD1B42BDA, 0xC7CFB546), "jp": (0xC45E8B3B, 0xD49F0120)}


def checksums(path):
    """The CRC-32 of the game's data and of its code in an APK, None for what is not in it."""
    with ZipFile(path) as apk:
        files = {info.filename: info.CRC for info in apk.infolist()}
    return files.get(DATA), files.get(CODE)


def unpack(chosen, folder):
    """The APKs inside an .apkm, .xapk or .apks file. An APK holds none."""
    with ZipFile(chosen) as archive:
        inside = [] if MANIFEST in archive.namelist() else [info for info in archive.infolist() if info.filename.lower().endswith(".apk")]
        for number, info in enumerate(inside):
            with archive.open(info) as source, (folder / f"{number}.apk").open("wb") as out:
                shutil.copyfileobj(source, out, 1 << 20)
    return [folder / f"{number}.apk" for number in range(len(inside))]


def entries(apk):
    """Every file in an open APK, with its line in the list at the APK's end."""
    apk.fp.seek(apk.start_dir)
    for info in apk.infolist():
        line = apk.fp.read(46)
        yield apk.fp, info, line + apk.fp.read(sum(struct.unpack("<3H", line[28:34])))


def assemble(base, code, missing, out):
    """Write the complete APK.

    missing is what the parts lack: the manifest as it stands in the APK, the signature, and the manifest's line in the
    list of files.
    """
    manifest = 30 + sum(struct.unpack_from("<2H", missing, 26)) + struct.unpack_from("<I", missing, 18)[0]
    line = len(missing) - 46 - len(MANIFEST)
    with ZipFile(base) as data, ZipFile(code) as libraries, out.open("wb") as apk:
        members = [entry for entry in entries(data) if entry[1].filename != MANIFEST and not entry[1].filename.startswith("lib/")]
        # The folders are in alphabetical order.
        at = next((n for n, (_, info, _) in enumerate(members) if info.filename > "lib/"), len(members))
        members[at:at] = [entry for entry in entries(libraries) if entry[1].filename.startswith("lib/arm64-v8a/")]
        apk.write(missing[:manifest])
        listing = [missing[line:]]
        for part, info, record in members:
            start, name = apk.tell(), record[46 : 46 + struct.unpack_from("<H", record, 28)[0]]
            # Uncompressed files start at a multiple of 4 bytes, libraries at one of 4096.
            step = 1 if info.compress_type != ZIP_STORED else 4096 if name.endswith(b".so") else 4
            padding = -(start + 30 + len(name)) % step
            apk.write(b"PK\3\4" + record[6:30] + struct.pack("<H", padding) + name + bytes(padding))
            part.seek(info.header_offset + 26)
            part.seek(info.header_offset + 30 + sum(struct.unpack("<2H", part.read(4))))
            apk.write(part.read(info.compress_size))
            listing.append(record[:42] + struct.pack("<I", start) + record[46:])
        apk.write(missing[manifest:line])
        start = apk.tell()
        apk.write(b"".join(listing))
        apk.write(struct.pack("<4s4H2IH", b"PK\5\6", 0, 0, len(listing), len(listing), apk.tell() - start, start, 0))


def complete_apk(chosen, folder, missing):
    """The complete APK: the chosen file itself, or one put together in folder from a split download.

    missing(region) gives what the parts lack. Any other file comes back as it is, so check the result as usual.
    """
    result = folder / "game.apk"
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        try:
            unpacked = unpack(chosen, Path(tmp))
            found = {part: checksums(part) for part in unpacked or [chosen]}
        except (BadZipFile, EOFError, zlib.error):
            with chosen.open("rb") as stream:
                if stream.read(2) != b"PK":
                    return chosen
            raise ValueError(f"{chosen.name} is damaged. Get it again and choose the new copy.") from None
        for part, sums in found.items():
            if None not in sums:
                return part.replace(result) if unpacked else chosen
        if not unpacked and any(found[chosen]):
            # One of two loose parts. The other one is beside it.
            for other in chosen.parent.glob("*.apk"):
                with contextlib.suppress(OSError, BadZipFile):
                    found.setdefault(other, checksums(other))
        for region, wanted in REGIONS.items():
            base, code = (next((part for part, sums in found.items() if sums[n] == wanted[n]), None) for n in (0, 1))
            if base and code and (unpacked or chosen in (base, code)):
                assemble(base, code, missing(region), result)
                return result
            if (base or code) and (unpacked or chosen in (base, code)):
                raise ValueError(
                    "This is only one part of the game. Keep both parts (base.apk and the one with arm64_v8a "
                    "in its name) in one folder and choose either, or choose the whole .apkm, .xapk or .apks file."
                )
    return chosen
