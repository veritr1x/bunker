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


# Library-only BL sites and targets, Global followed by Japanese. Both games
# share these checks with normal progression. Leave the methods themselves alone.
_LIBRARY_CALLS = (
    (0x272A3C8, 0x2760698, 0x22B0668, 0x22E6604),  # IsClearQuest
    (0x272A480, 0x2760698, 0x22B0720, 0x22E6604),  # IsClearQuest
    (0x272A7CC, 0x24BE66C, 0x22B0A6C, 0x20471E8),  # EvaluateCondition
    (0x2725FA0, 0x24BE66C, 0x22AC240, 0x20471E8),  # EvaluateCondition
    (0x21D49B8, 0x27286D8, 0x1D76690, 0x22AE978),  # IsUnlockSecondStill
    (0x2725D30, 0x2746478, 0x22ABFD0, 0x22CC3E4),  # IsReleasedMovie
    (0x272601C, 0x279EDE0, 0x22AC2BC, 0x2324D4C),  # IsUnlock
    (0x272A9A4, 0x2729A18, 0x22B0C44, 0x22AFCB8),  # IsUnlockCharacter
    (0x272AF7C, 0x2729A18, 0x22B121C, 0x22AFCB8),  # IsUnlockCharacter
    (0x2728690, 0x272B5B4, 0x22AE930, 0x22B1854),  # IsUnlockEvent
    (0x272C938, 0x272D004, 0x22B2BD8, 0x22B32A4),  # IsUnlockEventStory
    (0x21C6478, 0x27287B8, 0x1D68150, 0x22AEA58),  # IsUnlockEndContentsLibrary
    (0x20FF270, 0x27287B8, 0x1CA0CC8, 0x22AEA58),  # IsUnlockEndContentsLibrary
    (0x272B0E8, 0x272B128, 0x22B1388, 0x22B13C8),  # IsUnlockEndCharacter
    (0x272CB70, 0x272D124, 0x22B2E10, 0x22B33C4),  # IsUnlockEndStory
    (0x21C6484, 0x27287C0, 0x1D6815C, 0x22AEA60),  # IsUnlockLimitContentLibrary
    (0x20FF294, 0x27287C0, 0x1CA0CEC, 0x22AEA60),  # IsUnlockLimitContentLibrary
    (0x2727F50, 0x272B3E0, 0x22AE1F0, 0x22B1680),  # IsCompleteClearLevel
    (0x272CDB8, 0x272B3E0, 0x22B3058, 0x22B1680),  # IsCompleteClearLevel
    (0x274CB34, 0x274C8A4, 0x22D2AA0, 0x22D2810),  # IsUnlockPanel
    (0x274C380, 0x274C4F0, 0x22D22EC, 0x22D245C),  # IsUnlockPanelPage
    (0x2728CB0, 0x2758464, 0x22AEF50, 0x22DE3D0),  # IsPlayedSeasonId
    (0x27290D0, 0x26FCACC, 0x22AF370, 0x2282E0C),  # IsAcquiredCostume (report headings)
    (0x2781360, 0x27247F8, 0x23072CC, 0x22AAA98),  # HasReport
    (0x21D2828, 0x27247F8, 0x1D74500, 0x22AAA98),  # HasReport
    (0x20FAEB4, 0x26DF638, 0x1C9C90C, 0x2265B64),  # HasCageMemory (tab)
    (0x21C5B8C, 0x2724518, 0x1D67864, 0x22AA7B8),  # HasCageMemory (entries)
    (0x26DF5EC, 0x2724518, 0x2265B18, 0x22AA7B8),  # HasCageMemory (entries)
    (0x20FAEF0, 0x27950E0, 0x1C9C948, 0x231B04C),  # HasStainedGlass
    (0x20FD978, 0x2794F20, 0x1C9F3D0, 0x231AE8C),  # HasTargetStainedGlass
)


def library_story_sites(region):
    """Route just the Library's questions through a switch set at launch.

    On both pinned 3.7.1 images the load commands end before 0x3000, __text
    starts at or after 0x4BE0 and __TEXT is executable. Use zero padding just
    before __text. The last word of __DATA is zero-fill padding after __common.
    The launcher only sets that byte, never writes code on the device.
    """
    column, flag = {"global": (0, 0x6787FFC), "jp": (2, 0x6027FFC)}[region]
    entry = 0x4800
    yes = entry + 16 * len(_LIBRARY_CALLS)
    sites = [(yes, 0, 0x52800020), (yes + 4, 0, 0xD65F03C0)]  # mov w0, #1; ret

    def branch(at, target, link=False):
        delta = target - at
        if delta % 4 or not -(1 << 27) <= delta < (1 << 27):
            raise ValueError("Library branch outside ARM64 range")
        return (0x94000000 if link else 0x14000000) | ((delta // 4) & 0x03FFFFFF)

    for index, row in enumerate(_LIBRARY_CALLS):
        at, target = row[column : column + 2]
        pc = entry + index * 16
        pages = (flag >> 12) - (pc >> 12)
        sites.extend(
            (
                (at, branch(at, target, True), branch(at, pc, True)),
                (pc, 0, 0x90000010 | ((pages & 3) << 29) | ((pages >> 2) << 5)),  # adrp x16, flag
                (pc + 4, 0, 0x39400210 | ((flag & 4095) << 10)),  # ldrb w16, [x16, #offset]
                (pc + 8, 0, 0x35000010 | (((yes - pc - 8) // 4) << 5)),  # cbnz w16, yes
                (pc + 12, 0, branch(pc + 12, target)),  # keep the original return address
            )
        )
    return tuple(sites)
