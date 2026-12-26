"""What a Bunker APK records about itself, so it can update in place.

Every APK carries assets/lunar/build.json (and the game's original binary
manifest as assets/lunar/game-manifest.xml). An update keeps the game's
entries as they are and replaces Bunker's: the dex files after the game's
own, the libraries the launcher brought, and assets/chaquopy and assets/lunar.
The notices (assets/notices/, notice_pack.py) stay unless the update brings a
new pack; build.json's "notices" names the pack the APK carries.
"""

import re

# Bump when a release changes how the game itself is patched (its library,
# metadata, master data or manifest edits): such an update needs the web builder.
GAME_PATCH = 1
VERSION_ENTRY = "assets/lunar/bunker-version.txt"
COMPANION_PATCH_ENTRY = "assets/lunar/game-patch.txt"


def android_version_code(version):
    """Order Android updates by Bunker release while Unity keeps its game version."""
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:\+[\w.-]+)?", version)
    if not match:
        raise ValueError(f"Invalid Bunker version: {version!r}")
    major, minor, patch = map(int, match.groups())
    code = major * 1_000_000 + minor * 1_000 + patch
    if minor >= 1000 or patch >= 1000 or not 1 <= code <= 2_100_000_000:
        raise ValueError(f"Bunker version outside Android versionCode range: {version!r}")
    return code


def companion_version_code(companion):
    if VERSION_ENTRY not in companion.namelist():
        raise ValueError("The launcher bundle is missing its Bunker version")
    return android_version_code(companion.read(VERSION_ENTRY).decode().strip())


def check_companion(companion):
    """A newer web patcher must not package an older on-device updater."""
    names = companion.namelist()
    if COMPANION_PATCH_ENTRY not in names or companion.read(COMPANION_PATCH_ENTRY).decode().strip() != str(GAME_PATCH):
        raise RuntimeError(
            "The launcher bundle is out of date for this game patch. Rebuild the launcher with this builder before packaging."
        )


NOT_ORIGINAL = "Not an original game APK: "


def check_game_dex(game):
    """The number of the game's dex files, all of which Android will load; refuses any other APK.

    Android loads classes.dex, classes2.dex and so on, and stops at the first one that is missing or is
    not a dex file. The launcher's dex files go after the game's, so in a re-packed APK with a gap or a
    dummy file among them the launcher would never load: the app would close as it opens."""
    names = [n for n in game.namelist() if re.fullmatch(r"classes\d*\.dex", n)]
    if not names:
        raise RuntimeError(NOT_ORIGINAL + "classes.dex is missing")
    # Only classes.dex, classes2.dex, classes3.dex… are names Android loads.
    for name in sorted(names):
        if not re.fullmatch(r"classes([2-9]|[1-9]\d+)?\.dex", name):
            raise RuntimeError(NOT_ORIGINAL + name + " does not belong. Use the unmodified 3.7.1 APK.")
    expected = ["classes.dex"] + ["classes%d.dex" % n for n in range(2, len(names) + 1)]
    for name in expected:
        if name not in names:
            raise RuntimeError(NOT_ORIGINAL + name + " is missing. Use the unmodified 3.7.1 APK.")
    for name in expected:
        with game.open(name) as entry:
            head = entry.read(8)
        # A dex header is 112 bytes and starts "dex\n", three digits and a zero byte.
        if game.getinfo(name).file_size < 112 or not re.fullmatch(rb"dex\n\d{3}\0", head):
            raise RuntimeError(NOT_ORIGINAL + name + " is not a dex file. Use the unmodified 3.7.1 APK.")
    return len(expected)


def describe(companion, game_dex, port_offset, notices=None, app_id=None, app_name=None):
    """build.json for an APK made from the companion (launcher) APK; notices is the notice pack's sha256.
    app_id and app_name are a second copy's package and label, kept so updates keep them."""
    names = companion.namelist()
    version = companion.read(VERSION_ENTRY).decode().strip() if VERSION_ENTRY in names else "dev"
    info = {
        "version": version,
        "gamePatch": GAME_PATCH,
        "portOffset": int(port_offset),
        "gameDex": int(game_dex),
        "bunkerLibs": sorted(n for n in names if n.startswith("lib/arm64-v8a/")),
    }
    if notices:
        info["notices"] = notices
    if app_id:
        info["appId"] = app_id
    if app_name:
        info["appName"] = app_name
    return info


def is_bunker_entry(name, info):
    """Whether an APK entry came from Bunker rather than the game."""
    m = re.fullmatch(r"classes(\d*)\.dex", name)
    if m:
        return int(m.group(1) or 1) > info["gameDex"]
    return name in info["bunkerLibs"] or name.startswith(("assets/chaquopy/", "assets/lunar/"))


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--version-code", metavar="BUNKER_VERSION")
    version = parser.parse_args().version_code
    print(android_version_code(version) if version is not None else GAME_PATCH)
