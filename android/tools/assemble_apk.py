#!/usr/bin/env python3
"""Build the offline APK by editing the original APK's files directly.

  assemble_apk.py --apk ORIGINAL.apk --master 20240404193219.bin.e \\
      --companion-apk app-release.apk --output bunker.unsigned.apk

Unlike package_game.py, this needs no apktool, Android SDK or Java, so it can
also run in a browser. It patches the game library and metadata with the
pinned lunar-scripts code, edits the compiled manifest, appends the launcher
and server from the companion APK, and writes an unsigned, aligned APK.
Sign the result yourself, for example with apksigner or uber-apk-signer.

The Facebook-login code patches need a decompiler, so they are not applied:
the game's Facebook account link is unavailable. Offline play, Tools and save
import do not use it.
"""

import argparse
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import struct
import sys
import tempfile
import zipfile
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parent))
import axml  # noqa: E402
import build_info  # noqa: E402
import notice_pack  # noqa: E402
import privacy  # noqa: E402
import game_patch  # noqa: E402
from axml import Attr, Element  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "upstream/lunar-scripts"
# Pod Programs' master-data patcher. With nothing picked it opens everything to
# 31 December 2099, which the server treats as never ending, and hides ads.
# Pod Programs' copy (scripts/prepare.py): the upstream patcher with Bunker's additions (patches/*-bunker-*.patch).
MASTER_PATCHER = ROOT / "android/app/src/main/python/patcher/patch_masterdata.py"
GRPC, HTTP = "127.0.0.1:8003", "127.0.0.1:8080"


def addresses(port_offset=0):
    """The game's loopback addresses, moved by the build's port offset."""
    if not 0 <= port_offset <= 65535 - 8080:
        raise ValueError(f"Port offset must be 0–{65535 - 8080}")
    return f"127.0.0.1:{8003 + port_offset}", f"127.0.0.1:{8080 + port_offset}"


PACKAGE = "com.square_enix.android_googleplay.nierspww"
MASTER = "20240404193219.bin.e"
LIB, METADATA = "lib/arm64-v8a/libil2cpp.so", "assets/bin/Data/Managed/Metadata/global-metadata.dat"
SETTINGS = "assets/bin/Data/globalgamemanagers"

# Android attribute resource IDs (stable across platform versions).
NAME, VALUE, THEME, AUTHORITIES = 0x01010003, 0x01010024, 0x01010000, 0x01010018
LABEL = 0x01010001
VERSION_CODE = 0x0101021B
MIN_SDK, EXTRACT_NATIVE, CLEARTEXT, PAGE_SIZE_COMPAT = 0x0101020C, 0x010104EA, 0x010104EC, 0x010106AB
APP_CATEGORY, APP_CATEGORY_GAME = 0x01010545, 0
THEME_MATERIAL_LIGHT_NO_ACTION_BAR = 0x01030241
PAGE_SIZE_COMPAT_ENABLED = 32

# The ad and analytics libraries can't reach their servers offline but still start
# with the game. These providers start them before the game's own code runs; the
# game's Facebook account link is unavailable anyway (see above).
SDK_PROVIDERS = (
    "com.google.android.gms.ads.MobileAdsInitProvider",
    "com.applovin.sdk.AppLovinInitProvider",
    "com.ironsource.lifecycle.IronsourceLifecycleProvider",
    "com.facebook.ads.AudienceNetworkContentProvider",
    "com.facebook.internal.FacebookInitProvider",
    "com.facebook.FacebookContentProvider",
)
# The libraries' own off switches. Firebase stays: the game waits for it to start.
SDK_SWITCHES = (
    ("firebase_data_collection_default_enabled", False),
    ("firebase_analytics_collection_deactivated", True),
    ("firebase_crashlytics_collection_enabled", False),
    ("firebase_messaging_auto_init_enabled", False),
    ("com.facebook.sdk.AutoInitEnabled", False),
    ("com.facebook.sdk.AutoLogAppEventsEnabled", False),
    ("com.facebook.sdk.AdvertiserIDCollectionEnabled", False),
)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_cli(module, *args):
    old = sys.argv
    sys.argv = [module.__name__, *map(str, args)]
    try:
        module.main()
    except SystemExit as e:
        if e.code not in (None, 0):
            raise RuntimeError(f"{module.__name__} failed: {e.code}")
    finally:
        sys.argv = old


def patch_game_files(game, work, port_offset=0):
    """Hash-check the region, then patch copies without reading the whole library."""
    for name in (LIB, METADATA):
        target = work / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with game.open(name) as source, open(target, "wb") as dest:
            shutil.copyfileobj(source, dest, 1 << 20)
    root = axml.parse(game.read("AndroidManifest.xml")).root
    expected = game_patch.profile_for_manifest(root.get("package", ns=None).raw, root.get("versionName").raw)
    with open(work / LIB, "rb") as handle:
        digest = hashlib.sha256()
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    metadata = (work / METADATA).read_bytes()
    profile = game_patch.identify_hashes(digest.hexdigest(), hashlib.sha256(metadata).hexdigest(), expected)
    game_patch.patch_library_file(work / LIB, profile, port_offset)
    (work / METADATA).write_bytes(game_patch.patch_metadata(metadata, profile, port_offset))
    privacy.patch_library_file(work / LIB, profile=profile)
    return work / LIB, work / METADATA


def font_tools():
    """game_fonts.py, loaded only by a full build.

    It needs fontTools, which the app does not carry: an update on the device keeps the game's
    fonts as built and must not load it.
    """
    import game_fonts  # noqa: PLC0415 - needs fontTools; an update on the device has none

    return game_fonts


def patch_font_entries(game, work, log=print):
    """Copies of the game's font files with the letters added (game_fonts.py): APK entry name → patched copy."""
    game_fonts = font_tools()
    patched = {}
    names = set(game.namelist())
    for name in game_fonts.ANDROID_FONT_FILES:
        if name not in names:
            raise RuntimeError(f"The game's font file {name} is missing; this game version is not supported")
        target = Path(work) / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with game.open(name) as source, open(target, "wb") as dest:
            shutil.copyfileobj(source, dest, 1 << 20)
        patched[name] = target
    game_fonts.patch_game_fonts(list(patched.values()), log=log)
    return patched


def patch_unity_connect(settings):
    """Turn off Unity Connect, which sends Unity's own analytics to cdp.cloud.unity3d.com.

    UnityConnectSettings in globalgamemanagers starts with m_Enabled and
    m_TestMode (aligned to 4 bytes), then its old event URL. Already off is fine."""
    url = b"\x2b\x00\x00\x00https://api.uca.cloud.unity3d.com/v1/events"
    at = settings.find(url)
    if at < 4 or settings.find(url, at + 1) != -1 or settings[at - 4 : at] not in (b"\x01\0\0\0", b"\0\0\0\0"):
        raise RuntimeError("Unsupported game data: expected 3.7.1 Unity Connect settings")
    return settings[: at - 4] + b"\0" + settings[at - 3 :]


def patch_master(original):
    with tempfile.TemporaryDirectory() as work:
        source, target = Path(work) / "in.bin.e", Path(work) / "out.bin.e"
        source.write_bytes(original)
        run_cli(load("patch_masterdata", MASTER_PATCHER), "--input", source, "--output", target)
        return target.read_bytes()


COMPONENT_TAGS = ("application", "activity", "activity-alias", "service", "receiver", "provider", "instrumentation")
PERMISSION_TAGS = ("permission", "permission-tree", "permission-group", "uses-permission")
PERMISSION_ATTRS = ("permission", "readPermission", "writePermission")


def rename_package(manifest, old, new):
    """Gives a second copy its own package (the builder's App ID): every name Android requires
    to be unique per device moves with it. Class names stay, they name code in the game's dex."""

    def moved(value):
        return new + value[len(old) :] if value == old or value.startswith(old + ".") else value

    inside = re.compile(r"(?<![^.])" + re.escape(old) + r"(?![^.])")  # a whole dotted part, e.g. cct.<package>
    for element in manifest.iter():
        name = element.get("name")
        if element.name in COMPONENT_TAGS and name is not None and name.raw:
            if name.raw.startswith("."):
                name.raw = old + name.raw
            elif "." not in name.raw:
                name.raw = old + "." + name.raw
        elif element.name in PERMISSION_TAGS and name is not None and name.raw:
            name.raw = moved(name.raw)
        for attr in element.attrs:
            if attr.ns != axml.ANDROID_NS or attr.type != axml.TYPE_STRING or not attr.raw:
                continue
            if attr.name == "authorities":
                attr.raw = ";".join(moved(part) for part in attr.raw.split(";"))
            elif attr.name in PERMISSION_ATTRS:
                attr.raw = moved(attr.raw)
            elif attr.name in ("host", "taskAffinity"):
                attr.raw = inside.sub(new, attr.raw)
    manifest.get("package", ns=None).raw = new


RESOURCE_PACKAGE_NAME = 128  # ResTable_package.name: UTF-16 code units, ending in 0


def rename_resource_package(table, old, new):
    """resources.arsc with the game's package chunk named new. Unity looks up its own strings by
    the app's package name (getIdentifier(..., getPackageName())), so it must match the manifest."""
    if len(new) >= RESOURCE_PACKAGE_NAME:
        raise ValueError(f"The App ID must be at most {RESOURCE_PACKAGE_NAME - 1} characters on Android")
    table = bytearray(table)
    kind, header, size = struct.unpack_from("<HHI", table, 0)
    at = header + struct.unpack_from("<I", table, header + 4)[0]  # past the global string pool
    renamed = 0
    while at < size:
        kind, _, chunk = struct.unpack_from("<HHI", table, at)
        if kind == 0x0200:
            name = bytes(table[at + 12 : at + 12 + 2 * RESOURCE_PACKAGE_NAME]).decode("utf-16-le").split("\0")[0]
            if name == old:
                table[at + 12 : at + 12 + 2 * RESOURCE_PACKAGE_NAME] = new.encode("utf-16-le").ljust(2 * RESOURCE_PACKAGE_NAME, b"\0")
                renamed += 1
        at += chunk
    if not renamed:
        raise RuntimeError(f"The game's resources have no package {old}")
    return bytes(table)


def set_label(app, name):
    """The name under the icon: the application's label and the launcher entry's own."""
    app.set(Attr.string("label", name, LABEL))
    for activity in app.find_all("activity") + app.find_all("activity-alias"):
        if any(
            c.get("name") and c.get("name").raw == "android.intent.category.LAUNCHER"
            for f in activity.find_all("intent-filter")
            for c in f.find_all("category")
        ):
            activity.set(Attr.string("label", name, LABEL))


def patch_manifest(game_manifest, companion_manifest, port_offset=0, app_id=None, app_name=None, *, version_code=None):
    doc = axml.parse(game_manifest)
    companion = axml.parse(companion_manifest).root
    manifest = doc.root
    if version_code is not None:
        manifest.set(Attr.integer("versionCode", version_code, VERSION_CODE))
    package = manifest.get("package", ns=None).raw
    app = manifest.find_all("application")[0]
    for sdk in manifest.find_all("uses-sdk"):
        sdk.set(Attr.integer("minSdkVersion", 28, MIN_SDK))
    # Permissions the launcher and server need, ahead of the game's own.
    have = {p.get("name").raw for p in manifest.find_all("uses-permission")}
    position = manifest.children.index(manifest.find_all("uses-sdk")[0]) + 1
    for permission in companion.find_all("uses-permission"):
        if permission.get("name").raw not in have:
            manifest.children.insert(position, permission)
            position += 1
    app.set(Attr.boolean("extractNativeLibs", True, EXTRACT_NATIVE))
    app.set(Attr.boolean("usesCleartextTraffic", True, CLEARTEXT))
    # The game already sets isGame; the category is what Android's Game Mode and Game Dashboard read.
    app.set(Attr.integer("appCategory", APP_CATEGORY_GAME, APP_CATEGORY))
    # The game's Unity libraries use 4 KB pages; ask Android for compatibility.
    app.set(Attr.integer("pageSizeCompat", PAGE_SIZE_COMPAT_ENABLED, PAGE_SIZE_COMPAT))
    # The launcher replaces the game's launcher entry and opens the game itself.
    game_activity = None
    for activity in app.find_all("activity") + app.find_all("activity-alias"):
        for intent in activity.find_all("intent-filter"):
            if any(c.get("name") and c.get("name").raw == "android.intent.category.LAUNCHER" for c in intent.find_all("category")):
                game_activity = activity.get("name").raw
                activity.children.remove(intent)
    if not game_activity:
        raise RuntimeError("Cannot find the game's launcher activity")
    if game_activity.startswith("."):
        game_activity = package + game_activity
    elif "." not in game_activity:
        game_activity = package + "." + game_activity
    for provider in app.find_all("provider"):
        if provider.get("name").raw in SDK_PROVIDERS:
            app.children.remove(provider)
    meta = {m.get("name").raw: m for m in app.find_all("meta-data")}
    for name, on in SDK_SWITCHES:
        if name in meta:
            meta[name].set(Attr.boolean("value", on, VALUE))
        else:
            app.children.append(Element("meta-data", [Attr.string("name", name, NAME), Attr.boolean("value", on, VALUE)]))
    app.children.append(
        Element("meta-data", [Attr.string("name", "org.veritr1x.bunker.GAME_ACTIVITY", NAME), Attr.string("value", game_activity, VALUE)])
    )
    # The launcher and server read the ports the game was built for.
    app.children.append(
        Element("meta-data", [Attr.string("name", "org.veritr1x.bunker.PORT_OFFSET", NAME), Attr.integer("value", port_offset, VALUE)])
    )
    for source in companion.find_all("application")[0].children:
        if isinstance(source, Element) and source.name in ("activity", "service", "provider"):
            if source.name == "activity":
                source.set(Attr.reference("theme", THEME_MATERIAL_LIGHT_NO_ACTION_BAR, THEME))
            if source.name == "provider":  # Authorities are unique per device: use the game's.
                source.set(Attr.string("authorities", package + ".lunar_loopback", AUTHORITIES))
            app.children.append(source)
    if app_id:  # A second copy (the builder's App ID); the game's activity keeps its class name.
        rename_package(manifest, package, app_id)
    if app_name:
        set_label(app, app_name)
    privacy.harden_manifest(manifest)
    return axml.serialize(doc), game_activity


class ApkWriter:
    """Writes an APK: unchanged entries are copied raw; stored data is 4-byte aligned."""

    def __init__(self, out):
        self.out, self.entries, self.names = out, [], set()

    def _write(self, name, method, crc, compressed, size, data, flags=0):
        if name in self.names:
            raise RuntimeError(f"Duplicate file in the APK: {name}")
        self.names.add(name)
        encoded = name.encode()
        offset = self.out.tell()
        extra = b""
        if method == 0:
            # Pad the extra field so stored data starts on a 4-byte boundary
            # (16 KB for native libraries), as zipalign does.
            align = 16384 if name.endswith(".so") else 4
            start = offset + 30 + len(encoded)
            extra = b"\0" * ((-start) % align)
        self.out.write(
            struct.pack("<IHHHHHIIIHH", 0x04034B50, 20, flags & ~0x8, method, 0, 0x21, crc, compressed, size, len(encoded), len(extra))
            + encoded
            + extra
        )
        if isinstance(data, (bytes, bytearray)):
            self.out.write(data)
        else:
            data(self.out)
        self.entries.append((name, method, crc, compressed, size, offset, flags & ~0x8))

    def add(self, name, data, compress=True):
        crc = zlib.crc32(data)
        if compress:
            deflater = zlib.compressobj(6, zlib.DEFLATED, -15)
            packed = deflater.compress(data) + deflater.flush()
            self._write(name, 8, crc, len(packed), len(data), packed)
        else:
            self._write(name, 0, crc, len(data), len(data), data)

    def add_file(self, name, path, compress=True):
        """add() for a file on disk, without holding it whole (the browser build keeps files in memory)."""
        crc = size = 0
        with open(path, "rb") as source:
            for chunk in iter(lambda: source.read(1 << 20), b""):
                crc = zlib.crc32(chunk, crc)
                size += len(chunk)
        if compress:
            deflater = zlib.compressobj(6, zlib.DEFLATED, -15)
            packed = bytearray()
            with open(path, "rb") as source:
                for chunk in iter(lambda: source.read(1 << 20), b""):
                    packed += deflater.compress(chunk)
            packed += deflater.flush()
            self._write(name, 8, crc, len(packed), size, packed)
        else:

            def stream(out):
                with open(path, "rb") as source:
                    shutil.copyfileobj(source, out, 1 << 20)

            self._write(name, 0, crc, size, size, stream)

    def copy(self, source, info):
        """Copy an entry's compressed bytes from the source APK unchanged."""
        source.seek(info.header_offset)
        header = source.read(30)
        name_length, extra_length = struct.unpack_from("<HH", header, 26)
        start = info.header_offset + 30 + name_length + extra_length

        def stream(out):
            source.seek(start)
            left = info.compress_size
            while left:
                chunk = source.read(min(left, 1 << 20))
                out.write(chunk)
                left -= len(chunk)

        self._write(info.filename, info.compress_type, info.CRC, info.compress_size, info.file_size, stream, info.flag_bits)

    def close(self):
        directory = self.out.tell()
        central = bytearray()
        for name, method, crc, compressed, size, offset, flags in self.entries:
            encoded = name.encode()
            central += (
                struct.pack(
                    "<IHHHHHHIIIHHHHHII",
                    0x02014B50,
                    20,
                    20,
                    flags,
                    method,
                    0,
                    0x21,
                    crc,
                    compressed,
                    size,
                    len(encoded),
                    0,
                    0,
                    0,
                    0,
                    0,
                    offset,
                )
                + encoded
            )
        count = len(self.entries)
        eocd = struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, count, count, len(central), directory, 0)
        if hasattr(self.out, "finish"):  # apk_sign.StreamSigner: signs as it writes.
            self.out.finish(bytes(central), eocd)
        else:
            self.out.write(bytes(central) + eocd)


LICENSE_ENTRY = "assets/lunar/LUNAR_TEAR_LICENSE.txt"
# Lunar Tear's own licence: the repository's LICENSE is Bunker's, a different copyright.
LUNAR_TEAR_LICENSE = ROOT / "upstream/lunar-tear/LICENSE"


def lunar_tear_license(companion):
    """Lunar Tear's licence: the launcher's copy (build_native.sh), else the submodule's."""
    if LICENSE_ENTRY in companion.namelist():
        return companion.read(LICENSE_ENTRY)
    return LUNAR_TEAR_LICENSE.read_bytes()


def assemble(apk, master, companion_apk, output, log=print, port_offset=0, notices=None, app_id=None, app_name=None):
    with zipfile.ZipFile(apk) as game, zipfile.ZipFile(companion_apk) as companion, open(apk, "rb") as raw:
        build_info.check_companion(companion)
        names = set(game.namelist())
        for required in ("AndroidManifest.xml", LIB, METADATA, SETTINGS, "resources.arsc"):
            if required not in names:
                raise RuntimeError(f"Not the ARM64 game APK: {required} is missing")
        build_info.check_game_dex(game)
        log("Patching the game library and metadata…")
        patched_files = Path(tempfile.mkdtemp(prefix="game-"))
        try:
            lib, metadata = patch_game_files(game, patched_files, port_offset)
            log("Updating the manifest…")
            manifest, game_activity = patch_manifest(game.read("AndroidManifest.xml"), companion.read("AndroidManifest.xml"), port_offset,
                                                     app_id=app_id, app_name=app_name,
                                                     version_code=build_info.companion_version_code(companion))
            log("Patching master data…")
            original_master = Path(master).read_bytes()
            patched_master = patch_master(original_master)
            replaced = {"AndroidManifest.xml": manifest, LIB: lib, METADATA: metadata, SETTINGS: patch_unity_connect(game.read(SETTINGS))}
            if app_id:  # A second copy: its resources carry its package too (updates copy them as installed).
                original = axml.parse(game.read("AndroidManifest.xml")).root.get("package", ns=None).raw
                replaced["resources.arsc"] = rename_resource_package(game.read("resources.arsc"), original, app_id)
            log("Adding letters to the game's fonts…")
            replaced.update(patch_font_entries(game, patched_files, log))
            dex = [n for n in names if re.fullmatch(r"classes\d*\.dex", n)]
            next_dex = max(int(n[7:-4] or 1) for n in dex) + 1
            # output is a path, or something to write to (apk_sign.StreamSigner in the browser).
            streaming = hasattr(output, "write")
            temporary = None if streaming else Path(str(output) + ".partial")
            with contextlib.nullcontext(output) if streaming else open(temporary, "wb") as out:
                writer = ApkWriter(out)
                log("Writing the APK…")
                for info in game.infolist():
                    name = info.filename
                    # The publisher's signature no longer applies; you sign the result.
                    if name.startswith("META-INF/") and re.search(r"\.(SF|RSA|DSA|EC)$|MANIFEST\.MF$", name) or name == "stamp-cert-sha256":
                        continue
                    if name in replaced:
                        if isinstance(replaced[name], Path):
                            writer.add_file(name, replaced[name], compress=info.compress_type != 0)
                            replaced[name].unlink()  # In the browser this frees its memory.
                        else:
                            writer.add(name, replaced[name], compress=info.compress_type != 0)
                    else:
                        writer.copy(raw, info)
                for name in sorted(companion.namelist(), key=lambda n: (len(n), n)):
                    if re.fullmatch(r"classes\d*\.dex", name):
                        writer.add("classes%d.dex" % next_dex, companion.read(name))
                        next_dex += 1
                ours = {
                    "assets/lunar/" + MASTER,
                    "assets/lunar/original-master.bin.e",
                    LICENSE_ENTRY,
                    "assets/lunar/build.json",
                    "assets/lunar/game-manifest.xml",
                }
                for name in sorted(companion.namelist()):
                    if name.startswith(("lib/arm64-v8a/", "assets/chaquopy/", "assets/lunar/")) and name not in ours:
                        writer.add(name, companion.read(name))
                writer.add("assets/lunar/" + MASTER, patched_master)
                writer.add("assets/lunar/original-master.bin.e", original_master)
                writer.add(LICENSE_ENTRY, lunar_tear_license(companion))
                writer.add("assets/lunar/NOTO_OFL.txt", (font_tools().NOTO / "OFL.txt").read_bytes())
                if notices:
                    log("Adding the notices…")
                    for name, data, kind in notice_pack.entries(notices):
                        writer.add(name, data, compress=kind != zipfile.ZIP_STORED)
                # What an update in place needs (build_info.py).
                info = build_info.describe(
                    companion, len(dex), port_offset, notice_pack.sha256(notices) if notices else None, app_id=app_id, app_name=app_name
                )
                writer.add("assets/lunar/build.json", json.dumps(info, indent=1).encode())
                writer.add("assets/lunar/game-manifest.xml", game.read("AndroidManifest.xml"))
                writer.close()
        finally:
            shutil.rmtree(patched_files, ignore_errors=True)
        if temporary:
            os.replace(temporary, output)
    return game_activity


def update(installed_apk, companion_apk, output, log=print, notices=None):
    """Rebuilds an installed Bunker APK with a newer launcher and current telemetry controls.

    companion_apk is the launcher APK or the release's Android bundle. The
    installed APK's build.json says which entries are Bunker's; the master data
    and the game's original manifest stay, and so do the notices unless a new
    notice pack is given. Returns the new build.json."""
    with zipfile.ZipFile(installed_apk) as game, zipfile.ZipFile(companion_apk) as companion, open(installed_apk, "rb") as raw:
        build_info.check_companion(companion)
        names = set(game.namelist())
        if "assets/lunar/build.json" not in names or "assets/lunar/game-manifest.xml" not in names:
            raise RuntimeError("This update needs the web builder: this build is older than Bunker 1.0.0")
        old = json.loads(game.read("assets/lunar/build.json"))
        if old.get("gamePatch") != build_info.GAME_PATCH:
            raise RuntimeError("This update needs the web builder: it changes how the game itself is patched")
        if LIB not in names:
            raise RuntimeError("Not the ARM64 game APK: " + LIB + " is missing")
        log("Updating the manifest…")
        identity = axml.parse(game.read("assets/lunar/game-manifest.xml")).root
        profile = game_patch.profile_for_manifest(identity.get("package", ns=None).raw, identity.get("versionName").raw)
        manifest, _ = patch_manifest(game.read("assets/lunar/game-manifest.xml"), companion.read("AndroidManifest.xml"),
                                     old["portOffset"], app_id=old.get("appId"), app_name=old.get("appName"),
                                     version_code=build_info.companion_version_code(companion))
        # The game's fonts stay as built, so does the licence of the letters added to them.
        kept = {
            "assets/lunar/" + MASTER,
            "assets/lunar/original-master.bin.e",
            "assets/lunar/game-manifest.xml",
            "assets/lunar/NOTO_OFL.txt",
        }
        # Lunar Tear's licence comes with the launcher, replacing one an earlier build got wrong
        # (1.12.22 and 1.12.23 shipped Bunker's LICENSE under its name); a launcher without one keeps it.
        if LICENSE_ENTRY not in companion.namelist():
            kept.add(LICENSE_ENTRY)
        temporary = Path(str(output) + ".partial")
        try:
            with open(temporary, "wb") as out:
                writer = ApkWriter(out)
                log("Writing the APK…")
                for info in game.infolist():
                    name = info.filename
                    if name.startswith("META-INF/") and re.search(r"\.(SF|RSA|DSA|EC)$|MANIFEST\.MF$", name) or name == "stamp-cert-sha256":
                        continue
                    if name == "AndroidManifest.xml":
                        writer.add(name, manifest)
                    elif name == LIB:
                        writer.add(
                            name, privacy.patch_library(game.read(name), profile=profile), compress=info.compress_type != zipfile.ZIP_STORED
                        )
                    elif name == SETTINGS:  # Earlier builds left Unity Connect on.
                        writer.add(name, patch_unity_connect(game.read(name)), compress=info.compress_type != zipfile.ZIP_STORED)
                    elif notices and name.startswith(notice_pack.PREFIX):
                        continue
                    elif not build_info.is_bunker_entry(name, old) or name in kept:
                        writer.copy(raw, info)
                next_dex = old["gameDex"] + 1
                for name in sorted(companion.namelist(), key=lambda n: (len(n), n)):
                    if re.fullmatch(r"classes\d*\.dex", name):
                        writer.add("classes%d.dex" % next_dex, companion.read(name))
                        next_dex += 1
                for name in sorted(companion.namelist()):
                    if (
                        name.startswith(("lib/arm64-v8a/", "assets/chaquopy/", "assets/lunar/"))
                        and name not in kept
                        and name != "assets/lunar/build.json"
                        and not name.endswith(".bin.e")
                    ):
                        writer.add(name, companion.read(name))
                if notices:
                    log("Adding the notices…")
                    for name, data, kind in notice_pack.entries(notices):
                        writer.add(name, data, compress=kind != zipfile.ZIP_STORED)
                info = build_info.describe(
                    companion,
                    old["gameDex"],
                    old["portOffset"],
                    notice_pack.sha256(notices) if notices else old.get("notices"),
                    app_id=old.get("appId"),
                    app_name=old.get("appName"),
                )
                writer.add("assets/lunar/build.json", json.dumps(info, indent=1).encode())
                writer.close()
            os.replace(temporary, output)
        finally:
            temporary.unlink(missing_ok=True)
    return info


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--apk", type=Path, required=True, help="Original ARM64 game 3.7.1 APK")
    p.add_argument("--master", type=Path, required=True, help="Original 20240404193219.bin.e")
    p.add_argument("--companion-apk", type=Path, required=True, help="Built launcher APK (android/app)")
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--port-offset", type=int, default=0, help="Move the game's ports 8003/8080/3000 by this amount")
    p.add_argument("--notices", type=Path, default=ROOT / "inputs/bunker-notices.zip", help="Pinned notice pack (scripts/notices.py)")
    p.add_argument(
        "--app-id",
        help="A second copy's package name (with a port offset other than the first copy's); the web builder checks it, this does not",
    )
    p.add_argument("--app-name", help="A second copy's name under the icon")
    args = p.parse_args()
    game_activity = assemble(
        args.apk.resolve(strict=True),
        args.master.resolve(strict=True),
        args.companion_apk.resolve(strict=True),
        args.output.resolve(),
        port_offset=args.port_offset,
        notices=args.notices.resolve(strict=True),
        app_id=args.app_id,
        app_name=args.app_name,
    )
    print(f"Unsigned APK: {args.output}\nGame activity: {game_activity}\nSign it before installing.")


if __name__ == "__main__":
    main()
