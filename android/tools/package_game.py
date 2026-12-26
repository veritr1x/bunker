#!/usr/bin/env python3
"""Merge the locally built launcher/server into a user-supplied decoded game.

Run game_patch.py on the decoded directory first. This tool
does not download or distribute game files. It never edits the source APK.
"""

import argparse
import copy
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import privacy
import xml.etree.ElementTree as ET
import zipfile

from assemble_apk import SDK_PROVIDERS, SDK_SWITCHES, patch_unity_connect
import build_info
import axml
import game_fonts
import game_patch
import notice_pack

NS = "http://schemas.android.com/apk/res/android"
ET.register_namespace("android", NS)


def attr(name):
    return "{" + NS + "}" + name


def run(*args):
    subprocess.run([str(x) for x in args], check=True)


def apktool_versions(text, version_code):
    """Apktool can override manifest values from its decoded SDK and version info."""

    def replace(match):
        key = match["key"]
        value = 28 if key == "minSdkVersion" else version_code
        return f"{match['prefix']}{match['quote']}{value}{match['quote']}"

    return re.sub(
        r"""^(?P<prefix>[ \t]*(?P<key>minSdkVersion|versionCode):[ \t]*)(?P<quote>['"]?)\d+(?P=quote)(?=[ \t]*(?:#.*)?$)""",
        replace,
        text,
        flags=re.MULTILINE,
    )


def patch_local_reachability(game):
    """Let this local-only 3.7.1 client load assets with all radios disabled.

    Unity's reachability getter otherwise returns NotReachable in airplane mode,
    and Octo rejects a successful loopback download. Return LAN reachability.
    The RVA was resolved from the matching game's IL2CPP method metadata.
    Refuse unknown binaries rather than applying this offset speculatively.
    """
    path = game / "lib/arm64-v8a/libil2cpp.so"
    rva = 0x4910D4C
    # Patched where it lies: the browser build keeps files in memory.
    with open(path, "r+b") as f:
        try:
            segments = privacy.file_segments(f)
        except ValueError:
            raise RuntimeError("Expected the Android ARM64 game library")
        offset = next(
            (file_offset + rva - address for file_offset, address, size in segments if address <= rva and rva + 16 <= address + size), None
        )
        if offset is None:
            raise RuntimeError("Reachability method is outside executable ELF data")
        original = bytes.fromhex("f30f1ef8fd7b01a9")
        patched = bytes.fromhex("40008052c0035fd6")  # mov w0, #2; ret
        f.seek(offset)
        now = f.read(16)
        if now[:8] not in (original, patched) or now[8:] != bytes.fromhex("fd430091738401b0"):
            raise RuntimeError("Unsupported game binary: expected 3.7.1 reachability method")
        f.seek(offset)
        f.write(patched)
    print("Local asset reachability enabled (works with radios disabled)")


# Every Bunker APK is signed with the one public Bunker key, as the web builder signs (web/signing):
# any build installs over any other and keeps its data, and each can update itself (Updater.bunkerKey).
SIGNING_KEY = Path(__file__).resolve().parents[2] / "web/signing/bunker-key.p12"


def signing_args(tools, output):
    """apksigner's command to sign output with the public Bunker key (alias and password "bunker")."""
    return [
        tools / "apksigner",
        "sign",
        "--ks",
        SIGNING_KEY,
        "--ks-type",
        "PKCS12",
        "--ks-key-alias",
        "bunker",
        "--ks-pass",
        "pass:bunker",
        "--key-pass",
        "pass:bunker",
        output,
    ]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--decoded-dir", type=Path, required=True)
    p.add_argument("--companion-apk", type=Path, required=True)
    p.add_argument("--game-apk", type=Path, required=True, help="The original game APK (its manifest and dex count go into build.json)")
    p.add_argument("--sdk", type=Path, default=Path(os.environ.get("ANDROID_HOME", str(Path.home() / "Library/Android/sdk"))))
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--port-offset", type=int, default=0, help="The offset the game was patched with (ports 8003/8080/3000)")
    p.add_argument(
        "--notices",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "inputs/bunker-notices.zip",
        help="The notice pack (scripts/notices.py) for the game's Notices screen",
    )
    args = p.parse_args()
    args.notices = args.notices.resolve(strict=True)
    root = Path(__file__).resolve().parents[2]
    with zipfile.ZipFile(args.companion_apk) as bundle:
        build_info.check_companion(bundle)
        version_code = build_info.companion_version_code(bundle)
    game = args.decoded_dir.resolve()
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    settings = game / "assets/bin/Data/globalgamemanagers"
    settings.write_bytes(patch_unity_connect(settings.read_bytes()))
    # Letters the game's fonts lack (Polish, Vietnamese, Greek, Simplified Chinese…), from fonts/noto/.
    game_fonts.patch_game_fonts([game / name for name in game_fonts.ANDROID_FONT_FILES])
    library = game / "lib/arm64-v8a/libil2cpp.so"
    with zipfile.ZipFile(args.game_apk) as original_apk:
        identity = axml.parse(original_apk.read("AndroidManifest.xml")).root
    region = game_patch.profile_for_manifest(identity.get("package", ns=None).raw, identity.get("versionName").raw)
    privacy.patch_library_file(library, profile=region)
    manifest = game / "AndroidManifest.xml"
    tree = ET.parse(manifest)
    doc = tree.getroot()
    app = doc.find("application")
    doc.set(attr("versionCode"), str(version_code))
    if app is None:
        raise RuntimeError("Game manifest has no application")
    package = doc.attrib["package"]
    old = app.find("meta-data[@" + attr("name") + "='org.veritr1x.bunker.GAME_ACTIVITY']")
    original = old.get(attr("value")) if old is not None else None
    for activity in list(app.findall("activity")):
        if activity.get(attr("name")) == "org.veritr1x.bunker.MainActivity":
            app.remove(activity)
            continue
        for intent in list(activity.findall("intent-filter")):
            if any(x.get(attr("name")) == "android.intent.category.LAUNCHER" for x in intent.findall("category")):
                original = activity.get(attr("name"))
                activity.remove(intent)
    if not original:
        raise RuntimeError("Cannot identify the original game launcher")
    if original.startswith("."):
        original = package + original
    elif "." not in original:
        original = package + "." + original
    for entry in list(app):
        if entry.get(attr("name")) in [
            "org.veritr1x.bunker.GAME_ACTIVITY",
            "org.veritr1x.bunker.PORT_OFFSET",
            "org.veritr1x.bunker.ServerService",
            "org.veritr1x.bunker.ToolsActivity",
        ]:
            app.remove(entry)
    ET.SubElement(app, "meta-data", {attr("name"): "org.veritr1x.bunker.GAME_ACTIVITY", attr("value"): original})
    # The launcher and server read the ports the game was built for.
    ET.SubElement(app, "meta-data", {attr("name"): "org.veritr1x.bunker.PORT_OFFSET", attr("value"): str(args.port_offset)})
    for provider in list(app.findall("provider")):
        if provider.get(attr("name")) in SDK_PROVIDERS:
            app.remove(provider)
    for name, on in SDK_SWITCHES:
        meta = app.find("meta-data[@" + attr("name") + "='" + name + "']")
        if meta is None:
            meta = ET.SubElement(app, "meta-data", {attr("name"): name})
        meta.set(attr("value"), "true" if on else "false")
    app.set(attr("usesCleartextTraffic"), "true")
    app.set(attr("appCategory"), "game")
    app.set(attr("allowBackup"), "false")
    app.set(attr("extractNativeLibs"), "true")
    # The original Unity libraries use 4 KB ELF pages. Request Android's
    # compatibility loader explicitly, including after an APK update.
    app.set(attr("pageSizeCompat"), "enabled")
    companion = ET.parse(root / "android/app/src/main/AndroidManifest.xml").getroot()
    permissions = {x.get(attr("name")) for x in doc.findall("uses-permission")}
    for permission in companion.findall("uses-permission"):
        if permission.get(attr("name")) not in permissions:
            doc.insert(0, copy.deepcopy(permission))
    for name in ["activity", "service", "provider"]:
        for source in companion.findall("application/" + name):
            element = copy.deepcopy(source)
            element.set(attr("name"), "org.veritr1x.bunker" + element.get(attr("name")))
            if name == "activity":
                element.set(attr("theme"), "@android:style/Theme.Material.Light.NoActionBar")
            # Authorities are unique per device: use the game's, not the standalone companion's.
            if name == "provider":
                element.set(attr("authorities"), doc.get("package") + ".lunar_loopback")
            app.append(element)
    ET.indent(tree, space="    ")
    tree.write(manifest, encoding="utf-8", xml_declaration=True)
    # The wrapper uses Android 9+ file APIs. Preserve the game's target SDK to
    # avoid changing Unity's behavior; raise only its minimum supported version.
    yml = game / "apktool.yml"
    yml.write_text(apktool_versions(yml.read_text(), version_code))
    with zipfile.ZipFile(args.companion_apk) as source:
        for name in source.namelist():
            if name.startswith(("assets/lunar/", "assets/chaquopy/", "lib/arm64-v8a/")):
                dest = game / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(source.read(name))
    notices = game / "assets/lunar"
    notices.mkdir(parents=True, exist_ok=True)
    shutil.copy2(root / "upstream/lunar-tear/LICENSE", notices / "LUNAR_TEAR_LICENSE.txt")  # Lunar Tear's, not Bunker's LICENSE
    shutil.copy2(game_fonts.NOTO / "OFL.txt", notices / "NOTO_OFL.txt")
    # What an update in place needs (build_info.py): the game's own manifest and dex count.
    with zipfile.ZipFile(args.game_apk) as original, zipfile.ZipFile(args.companion_apk) as source:
        game_dex = sum(1 for n in original.namelist() if re.fullmatch(r"classes\d*\.dex", n))
        (notices / "build.json").write_text(
            json.dumps(
                build_info.describe(source, game_dex, args.port_offset, notice_pack.sha256(args.notices) if args.notices else None),
                indent=1,
            )
        )
        (notices / "game-manifest.xml").write_bytes(original.read("AndroidManifest.xml"))
    privacy.harden_text_manifest(manifest)
    unsigned = output.with_suffix(".unsigned.apk")
    merged = output.with_suffix(".merged.apk")
    run("apktool", "b", game, "-o", unsigned)
    shutil.copyfile(unsigned, merged)
    with zipfile.ZipFile(merged, "a") as target, zipfile.ZipFile(args.companion_apk) as source:
        dex = [n for n in target.namelist() if re.fullmatch(r"classes\d*\.dex", n)]
        index = max(int(re.search(r"\d+", n).group()) if re.search(r"\d+", n) else 1 for n in dex) + 1
        for name in sorted(n for n in source.namelist() if re.fullmatch(r"classes\d*\.dex", n)):
            target.writestr("classes%d.dex" % index, source.read(name), compress_type=zipfile.ZIP_DEFLATED)
            index += 1
        if args.notices:
            for name, data, kind in notice_pack.entries(args.notices):
                target.writestr(name, data, compress_type=kind)
    tools = args.sdk / "build-tools/36.0.0"
    if not tools.is_dir():
        raise RuntimeError("Install Android SDK build-tools; expected " + str(tools))
    run(tools / "zipalign", "-P", "16", "-f", "4", merged, output)
    run(*signing_args(tools, output))
    run(tools / "apksigner", "verify", "--verbose", output)
    run(tools / "zipalign", "-c", "-P", "16", "4", output)
    unsigned.unlink()
    merged.unlink()
    print("Combined APK:", output)
    print("Original game activity:", original)


if __name__ == "__main__":
    main()
