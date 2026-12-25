"""The Global and Japanese iOS games (3.7.1): which one an app is, and where Bunker's changes go.

Both games have the same code; in the Japanese UnityFramework it lies at other
addresses. Bunker's changes are written for the Global game (text_buffer.SITES,
scroll_snap.SITES, ...); for_region gives them for the Japanese game through
ios_region_map, which ios/tools/derive_ios_regions.py derives from both games'
IL2CPP metadata (method name and full signature, the same place in the method).

The game is told by its code, not by the IPA's name or bundle ID: the words at
Bunker's sites, before or after Bunker changed them. A bundle ID that is one of
the two games' own must agree with the code. A changed bundle ID (a second copy,
or signing with another team's ID) says nothing.
"""
import plistlib
import zipfile

import gimmick_capacity
import ios_region_map
import remain_days
import scroll_snap
import text_buffer
from bunker_ios_update import ADJUST_SITES

REGIONS = {
    "global": {"label": "Global (English/Korean)", "bundle_id": "com.square-enix.NieRSPww", "master": "20240404193219.bin.e"},
    "jp": {"label": "Japanese", "bundle_id": "com.square-enix.NieRSPjp", "master": "20240405123139.bin.e"},
}
UNITY = "Frameworks/UnityFramework.framework/UnityFramework"


def for_region(sites, region):
    """The (offset, original, patched) sites, written for the Global game, for this game."""
    if region == "global":
        return tuple(sites)
    if region != "jp":
        raise ValueError(f"Unknown game: {region}")
    return tuple(
        (
            ios_region_map.JP_OFFSETS[offset],
            ios_region_map.JP_ORIGINAL.get(offset, original),
            ios_region_map.JP_PATCHED.get(offset, patched),
        )
        for offset, original, patched in sites
    )


def fingerprint(region):
    """Sites that tell the games apart: each word is its original or Bunker's change in only one game."""
    return for_region(text_buffer.SITES + scroll_snap.SITES + remain_days.SITES + gimmick_capacity.SITES + ADJUST_SITES, region)


def identify(read_word):
    """ "global" or "jp", from read_word(offset) -> the UnityFramework's 32-bit word there (None past its end).
    RuntimeError for any other game."""
    found = [
        region for region in REGIONS if all(read_word(offset) in (original, patched) for offset, original, patched in fingerprint(region))
    ]
    if len(found) != 1:
        raise RuntimeError("Unsupported game: choose a decrypted Global (English/Korean) or Japanese 3.7.1 IPA")
    return found[0]


def identify_file(path):
    """The game of the UnityFramework at path, reading only the fingerprint's words."""
    with open(path, "rb") as handle:

        def read_word(offset):
            handle.seek(offset)
            raw = handle.read(4)
            return int.from_bytes(raw, "little") if len(raw) == 4 else None

        return identify(read_word)


def identify_stream(source):
    """The game of a UnityFramework read front to back from source (a zip entry), without keeping it."""
    wanted = {offset for region in REGIONS for offset, _, _ in fingerprint(region)}
    words, position, carry = {}, 0, b""
    while wanted:
        chunk = source.read(1 << 20)
        if not chunk:
            break
        data, start = carry + chunk, position - len(carry)  # a word can lie across two reads
        for offset in [o for o in wanted if start <= o and o + 4 <= start + len(data)]:
            words[offset] = int.from_bytes(data[offset - start : offset - start + 4], "little")
            wanted.discard(offset)
        position += len(chunk)
        carry = data[-3:]
    return identify(words.get)


def check_bundle_id(bundle_id, region):
    """Raises when the bundle ID is one game's own but the code is the other game's."""
    for name, profile in REGIONS.items():
        if bundle_id == profile["bundle_id"] and name != region:
            raise RuntimeError(
                f"The IPA's bundle ID ({bundle_id}) is the {profile['label']} game's, but its code is the {REGIONS[region]['label']} game's"
            )


def identify_ipa(ipa):
    """The game in an IPA: from its UnityFramework, checked against its bundle ID."""

    with zipfile.ZipFile(ipa) as archive:
        apps = {n.split("/")[1] for n in archive.namelist() if n.startswith("Payload/") and n.count("/") >= 2}
        apps = [a for a in apps if a.endswith(".app")]
        if len(apps) != 1:
            raise RuntimeError("Expected one app in Payload/")
        prefix = f"Payload/{apps[0]}/"
        info = plistlib.loads(archive.read(prefix + "Info.plist"))
        if prefix + UNITY not in archive.namelist():
            raise RuntimeError("Unsupported game: the IPA has no UnityFramework")
        with archive.open(prefix + UNITY) as source:
            region = identify_stream(source)
    check_bundle_id(info.get("CFBundleIdentifier"), region)
    return region
