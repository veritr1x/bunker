#!/usr/bin/env python3
"""Assemble the in-browser builder as a static site.

  build_site.py --companion-apk APK --framework DIR --python DIR [--output DIR]

The site holds the page, the Python build code and three bundles built from
this repository: the Android launcher, the iOS launcher framework and the iOS
Tools runtime. Master data is stripped from them; the player supplies it.
The optional Windows runtime contains translated game code. Serve the output folder over HTTP to test it.
"""

import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PYTHON = [
    # Lunar Tear's licence, which the APK ships as LUNAR_TEAR_LICENSE.txt when the launcher
    # has none (assemble_apk.lunar_tear_license). Release tags up to 1.12.23 read it from
    # /repo/LICENSE, so that path is served Lunar Tear's licence too (SOURCES), not Bunker's.
    "LICENSE",
    "upstream/lunar-tear/LICENSE",
    "web/webbuild.py",
    "android/tools/apk_sign.py",
    "android/tools/axml.py",
    "android/tools/assemble_apk.py",
    "android/tools/game_patch.py",
    "android/tools/game_fonts.py",
    "android/tools/build_info.py",
    "android/tools/notice_pack.py",
    "android/tools/privacy.py",
    "android/tools/telemetry_patches.json",
    "android/tools/telemetry_patches_jp.json",
    "android/tools/package_game.py",
    "ios/tools/package_ipa.py",
    "ios/tools/ipa_stream.py",
    "ios/tools/patch_game_ipa.py",
    "ios/python/ios_regions.py",
    "ios/python/ios_region_map.py",
    "android/tools/master_region.py",
    "ios/python/bunker_ios_update.py",
    "ios/python/gimmick_capacity.py",
    "ios/python/remain_days.py",
    "ios/python/guerrilla_unlock.py",
    "ios/python/scroll_snap.py",
    "ios/python/text_buffer.py",
    "upstream/lunar-scripts/android/patch_apk.py",
    "upstream/lunar-scripts/ios/patch_ipa.py",
    "app/patcher/patch_masterdata.py",  # prepared: scripts/prepare.py
    "web/signing/bunker-key.pem",
    "web/signing/bunker-cert.der",
    # The letters game_fonts.py adds to the game's fonts, and their licence.
    *sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "fonts/noto").iterdir()),
]
# Mirror paths served from another file of the repository.
SOURCES = {"LICENSE": "upstream/lunar-tear/LICENSE"}
PAGES_LIMIT = 100 * 1024 * 1024  # GitHub Pages refuses larger files.
PAGES_SITE_LIMIT = 1_000_000_000
NOTICE_PART_SIZE = 64 * 1024 * 1024
WINDOWS_FILES = {
    "compiler.mjs",
    "build-objects.mjs",
    "shard-worker.mjs",
    "compile-library.mjs",
    "toolchain.mjs",
    "translate.mjs",
    "apk.mjs",
    "game-plan.json",
    "heads-il2cpp.txt",
    "heads-unity.txt",
    "player-methods.mjs",
    "spring_group.entries",
    "liveness-edge.mjs",
    "lift.mjs",
    "lift.wasm",
    "poll.mjs",
    "poll.wasm",
    "coff.mjs",
    "coff.wasm",
    "gnu-link.mjs",
    "gnu-link.wasm",
    "binutils.mjs",
    "aarch64.bc",
    "link/runtime-link.json",
    "player.json",
    "package-exe.mjs",
    "player.part01",
    "master-worker.js",
    "master_digest.py",
    "patch_masterdata.py",
    "pyodide/pyodide.js",
    "pyodide/pyodide.asm.js",
    "pyodide/pyodide.asm.wasm",
    "pyodide/pyodide-lock.json",
    "pyodide/python_stdlib.zip",
}


DESKTOP_APKS = {
    "global": "9ded0797ee607b6892b531ba3a02f4c4510774f5fe098ccada78ccff881c9209",
    "jp": "25b6326c610290dd1f581fc3b41e60efb1126172aae45804d5345caa0b653609",
}
DESKTOP_MASTERS = {
    "global": ("20240404193219.bin.e", "60555788242de9a0580b0d86f6d109d67bd9cabd16d7bcda9b9a99745f270778"),
    "jp": ("20240405123139.bin.e", "13730fb40bafaeace7a4eedb3dc9029200bac3ccdc334035bb6d2aebc2209b69"),
}


def linux_release(path, metadata, region="global"):
    return check_linux_release(json.loads(path.read_bytes()), metadata, region)


def check_linux_release(pin, metadata, region):
    version = pin.get("reincompVersion")
    suffix = "-jp" if region == "jp" else ""
    if (
        not isinstance(version, str)
        or not re.fullmatch(r"\d+\.\d+\.\d+", version)
        or version != metadata.get("reincompVersion")
        or pin.get("bunkerVersion") != metadata["version"]
        or pin.get("asset") != f"reincomp-linux{suffix}-x86_64-{version}.tar.gz"
        or not isinstance(pin.get("sha256"), str)
        or not re.fullmatch("[a-f0-9]{64}", pin["sha256"])
        or type(pin.get("size")) is not int
        or pin["size"] <= 0
    ):
        raise ValueError("The Linux release must match the desktop browser kit and Bunker version")
    return pin


def published_jp(info, metadata):
    """Advertise the verified sibling site without copying a second kit."""
    if (
        not isinstance(info, dict)
        or info.get("separateSite") is not True
        or info.get("windows") is not True
        or not metadata.get("windows")
        or not metadata.get("linuxRelease")
        or info.get("reincompVersion") != metadata.get("reincompVersion")
        or not isinstance(info.get("windowsRuntime"), str)
        or not re.fullmatch("[a-f0-9]{64}", info["windowsRuntime"])
        or info["windowsRuntime"] == metadata.get("windowsRuntime")
        or not isinstance(info.get("linuxRelease"), dict)
    ):
        raise ValueError("The published Japanese desktop site must match this release")
    check_linux_release(info["linuxRelease"], metadata, "jp")
    release = {k: info[k] for k in ("separateSite", "windows", "reincompVersion", "windowsRuntime", "linuxRelease")}
    if info.get("windowsLocal") is True:
        release["windowsLocal"] = True
    if "switchRelease" in info:
        release["switchRelease"] = check_switch_release(info["switchRelease"], "jp")
    return release


SWITCH_LIMIT = 256 * 1024 * 1024
SWITCH_PART = 64 * 1024 * 1024


def check_notice_pin(pin):
    """Validate the size and digest shared by a Switch template and its notice archive."""
    if (not isinstance(pin, dict) or type(pin.get("size")) is not int or not 0 < pin["size"] <= SWITCH_LIMIT
            or not isinstance(pin.get("sha256"), str) or not re.fullmatch("[0-9a-f]{64}", pin["sha256"])):
        raise ValueError("Invalid Switch notice pack information")
    return {"size": pin["size"], "sha256": pin["sha256"]}


def check_web_romfs(image, versions=None):
    """Verify elf2nro's web-app RomFS and reject a filled or truncated image."""
    invalid = "Expected a Switch web runtime without game data"
    if len(image) < 512:
        raise ValueError(invalid)
    header = struct.unpack_from("<10Q", image)
    if (header[0] != 80 or header[9] != 512 or header[1] < header[9]
            or any(not header[i + 1] or header[i] + header[i + 1] != header[i + 2] for i in (1, 3, 5))
            or header[7] + header[8] != len(image) or header[8] > 8 * 1024 * 1024):
        raise ValueError(invalid)
    inputs = {b"base.apk", b"master.bin", b"region.txt"}
    required = inputs | {b"packages.bin", b"stdlib.zip", b"resource-setup.html", b"bootstrap.py"}
    # Never publish a user-filled original master, even if every other
    # input slot is empty. Only earlier templates lack this fourth slot.
    inputs.update((b"original-master.bin.e", b"notices.zip"))
    if versions and tuple(map(int, versions[1].split("."))) >= (1, 16, 0):
        required.add(b"original-master.bin.e")
    if versions and tuple(map(int, versions[1].split("."))) > (1, 17, 0):
        required.update((b"notice-pack.json", b"notices.zip"))
    notices = None
    expected = {}
    if versions:
        expected = {b"bunker.txt": versions[0].encode(), b"player.txt": versions[1].encode()}
        required.update(expected)
    seen = set()
    at = header[7]
    while at < len(image):
        if at + 32 > len(image):
            raise ValueError(invalid)
        parent, _, start, size, _, length = struct.unpack_from("<IIQQII", image, at)
        at += 32
        if (not length or at + length > len(image) or header[9] + start + size > header[1]
                or parent >= header[4] or start % 16):
            raise ValueError(invalid)
        name = bytes(image[at:at + length])
        next_entry = at + ((length + 3) & ~3)
        if any(image[at + length:next_entry]):
            raise ValueError(invalid)
        at = next_entry
        if name in inputs or name.lower().endswith((b".apk", b".bin.e")):
            slot = b"BUNKER_NX_INPUT/" + name + b"\n"
            begin = header[9] + start
            if parent or name not in inputs or size != len(slot) or image[begin:begin + size] != slot:
                raise ValueError(invalid)
        if parent == 0:
            if name in seen:
                raise ValueError(invalid)
            if name == b"notice-pack.json":
                if size > 256:
                    raise ValueError(invalid)
                begin = header[9] + start
                notices = check_notice_pin(json.loads(bytes(image[begin:begin + size])))
            if name in expected:
                begin = header[9] + start
                if image[begin:begin + size] != expected[name]:
                    raise ValueError("Switch template belongs to another Bunker or player release")
            seen.add(name)
    if at != len(image) or not required <= seen or (b"notices.zip" in seen) != bool(notices):
        raise ValueError(invalid)
    return notices


def check_switch_release(pin, region):
    if (not isinstance(pin, dict) or pin.get("region") != region or pin.get("format") not in (1, 2, 3)
            or not isinstance(pin.get("size"), int) or not 4096 <= pin["size"] <= SWITCH_LIMIT
            or (pin["format"] == 1 and pin["size"] > PAGES_LIMIT)
            or not isinstance(pin.get("sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", pin["sha256"])):
        raise ValueError("The Switch runtime must match the game region")
    result = {key: pin[key] for key in ("region", "format", "size", "sha256")}
    if "noticePack" in pin:
        result["noticePack"] = check_notice_pin(pin["noticePack"])
    return result


def switch_release(out, source, region="global", *, emulator=False, pages=False, versions=None):
    """Only accept a matching player template, never a player's downloaded game."""
    if region not in DESKTOP_APKS or not 4096 <= source.stat().st_size <= SWITCH_LIMIT:
        raise ValueError("Expected a Switch runtime without game data")
    data = source.read_bytes()
    offset = struct.unpack_from("<I", data, 24)[0]
    if data[16:20] != b"NRO0" or offset < 4096 or offset % 4096 or offset + 56 > len(data):
        raise ValueError("Invalid Switch NRO header")
    magic, version, icon, icon_size, nacp, nacp_size, romfs, size = struct.unpack_from("<4sI6Q", data, offset)
    if (magic != b"ASET" or version or icon != 56 or nacp != icon + icon_size or nacp_size != 0x4000
            or bool(romfs) != bool(size) or (romfs and romfs != nacp + nacp_size)
            or offset + nacp + nacp_size + size != len(data)):
        raise ValueError("Expected a Switch runtime without game data")
    notices = check_web_romfs(memoryview(data)[offset + romfs:], versions) if size else None
    kind = "emu" if emulator else "device"
    marker = f"BUNKER_NX_RUNTIME/1/{region}/{kind}\0".encode()
    if data.count(marker, 0, offset) != 1:
        raise ValueError(f"Expected the {region} Switch {kind} runtime")
    if pages and (emulator or not size):
        raise ValueError("Pages requires a console template with the embedded web application")
    pin = check_switch_release({"region": region, "format": 3 if pages else 2 if size else 1, "size": len(data),
                                "sha256": hashlib.sha256(data).hexdigest()}, region)
    if notices:
        pin["noticePack"] = notices
    if out is None and pages:
        # The companion already hosts this verified template.
        return pin
    folder = out / "switch"
    folder.mkdir(exist_ok=True, parents=True)
    if pages:
        # The browser verifies the original NRO, independent of the gzip implementation.
        packed = gzip.compress(data, compresslevel=6, mtime=0)
        if len(packed) > PAGES_LIMIT:
            raise ValueError("The compressed Switch template is too large for Pages")
        (folder / f"{region}.nro.pack").write_bytes(packed)
    elif pin["format"] == 2:
        for part, at in enumerate(range(0, len(data), SWITCH_PART)):
            (folder / f"{region}.nro.{part}").write_bytes(memoryview(data)[at:at + SWITCH_PART])
    else:
        (folder / f"{region}.nro").write_bytes(data)
    return pin


def windows_bundle(source, target, bunker_version, region="global", *, master_only=False, prepared_only=False):
    source = source.resolve(strict=True)
    manifest = json.loads((source / "kit.json").read_text(encoding="utf-8"))
    files = manifest.get("files")
    if manifest.get("format") != 1 or not isinstance(files, dict) or not WINDOWS_FILES <= files.keys():
        raise ValueError("Incomplete Windows browser compiler manifest")
    if manifest.get("bunkerVersion") != bunker_version:
        raise ValueError(f"Expected a Windows compiler kit for Bunker {bunker_version}")
    if region not in DESKTOP_APKS or manifest.get("region", "global") != region:
        raise ValueError(f"Expected a {region} desktop kit")
    reincomp = manifest.get("reincompVersion")
    if reincomp is not None and (not isinstance(reincomp, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", reincomp)):
        raise ValueError("Invalid reincomp release version")
    for name, expected in files.items():
        path = Path(name)
        if (
            not name
            or "\\" in name
            or ":" in name
            or path.is_absolute()
            or ".." in path.parts
            or name.lower() == "kit.json"
            or name.lower().startswith("runtime/")
            or path.as_posix() != name
            or is_master(name)
            or path.suffix.lower() in {".apk", ".ipa", ".so", ".bin", ".e", ".db", ".exe", ".pak"}
        ):
            raise ValueError(f"Unexpected file in public Windows compiler kit: {name}")
        if master_only and not (path.suffix == ".mjs" or name.startswith("pyodide/") or name in {
            "game-plan.json", "link/runtime-link.json", "master-worker.js", "patch_masterdata.py", "master_digest.py"
        }):
            continue
        member = (source / path).resolve(strict=True)
        if not member.is_relative_to(source) or member.stat().st_size > PAGES_LIMIT:
            raise ValueError(f"Invalid Windows compiler file: {name}")
        with member.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError(f"Windows compiler file does not match its manifest: {name}")
        # Pages shares the native tools between projects. Omit the separate
        # browser compiler and linker after checking the full source kit.
        if prepared_only and (
            name == ("compiler.common01" if region == "jp" else "compiler.common02")
            or name.startswith("sources/")
            or (name.startswith("link/") and name != "link/runtime-link.json")
            or name
            in {
                "lift.wasm",
                "poll.wasm",
                "coff.wasm",
                "gnu-link.wasm",
                "aarch64.bc",
                "heads-il2cpp.txt",
                "heads-unity.txt",
                "spring_group.entries",
            }
        ):
            continue
        dest = target / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(member, dest)
    plan = json.loads((target / "game-plan.json").read_bytes())
    recipe = json.loads((target / "link/runtime-link.json").read_bytes())
    if plan.get("region", "global") != region or plan.get("apkSHA256") != DESKTOP_APKS[region] or recipe.get("region", "global") != region:
        raise ValueError(f"Game plan or linker does not match the {region} desktop kit")
    # Global kits predating region support did not carry a master fingerprint.
    if region == "jp" or "masterName" in plan or "masterSHA256" in plan:
        if (plan.get("masterName"), plan.get("masterSHA256")) != DESKTOP_MASTERS[region]:
            raise ValueError(f"Wrong master data in the {region} desktop kit")
    if not master_only:
        shutil.copyfile(source / "kit.json", target / "kit.json")
    return reincomp


def desktop_release(out, version, kit, runtime=None, linux=None, region="global", *, first_launch=False, pages=False):
    target = out / ("windows-jp" if region == "jp" else "windows")
    release = {"windows": True}
    if pages and (not runtime or first_launch):
        raise ValueError("Pages requires a prepared Windows runtime")
    reincomp = windows_bundle(kit, target, version, region, prepared_only=pages)
    if reincomp:
        release["reincompVersion"] = reincomp
    if runtime:
        release["windowsRuntime"] = prepared_windows_runtime(runtime, kit, target)
        index = json.loads((target / "kit.json").read_bytes())
        compiler = index.get("firstLaunchCompiler", {})
        if "exeSHA256" in compiler:
            parts = compiler.get("parts", [])
            if (
                not re.fullmatch("[a-f0-9]{64}", compiler["exeSHA256"])
                or parts[:2] != ["compiler.common01", "compiler.common02"]
                or len(parts) < 3
                or any(part not in index["files"] for part in parts)
            ):
                raise ValueError("Incomplete first-launch Windows compiler")
            release["windowsLocal"] = True
    else:
        offline = json.loads((target / "kit.json").read_bytes()).get("firstLaunchCompiler")
        if first_launch and not offline:
            raise ValueError("First-launch compilation requires a Windows kit with the offline compiler")
        if offline and not first_launch:
            raise ValueError("Supply the matching Windows runtime or explicitly select first-launch compilation")
        if first_launch:
            release["windowsFirstLaunch"] = True
    if linux:
        release["linuxRelease"] = linux_release(linux, {**release, "version": version}, region)
    return release


def prepared_windows_runtime(source, kit, target):
    """Copy the explicitly selected, verified Windows runtime into the site."""
    manifest = (source / "runtime.json").read_bytes()
    info = json.loads(manifest)
    kit_file = kit / "kit.json"
    if json.loads(kit_file.read_bytes()).get("preparedRuntimeFormat") != 1:
        raise ValueError("Rebuild the Windows kit with prepared runtime support")
    if info.get("format") != 1 or info.get("kitSHA256") != hashlib.sha256(kit_file.read_bytes()).hexdigest():
        raise ValueError("The prepared runtime was made for a different Windows kit")
    parts = info.get("parts")
    if not isinstance(parts, list) or not parts or not isinstance(info.get("size"), int) or info["size"] <= 0:
        raise ValueError("Incomplete prepared runtime manifest")
    chunks = info.get("chunks")
    if (
        not isinstance(chunks, list)
        or len(chunks) != (info["size"] + 4 * 1024**2 - 1) // (4 * 1024**2)
        or not all(isinstance(h, str) and re.fullmatch("[0-9a-f]{64}", h) for h in chunks)
    ):
        raise ValueError("Invalid prepared runtime installation checksums")
    dest = target / "runtime"
    dest.mkdir()
    for i, part in enumerate(parts, 1):
        name = f"runtime.part{i:03}"
        part_file = source / name
        length = part_file.stat().st_size
        if length != part["size"] or not 0 < length <= 32 * 1024**2:
            raise ValueError(f"Invalid prepared Windows runtime part {i}")
        data = part_file.read_bytes()
        if hashlib.sha256(data).hexdigest() != part["sha256"]:
            raise ValueError(f"Invalid prepared Windows runtime part {i}")
        (dest / name).write_bytes(data)
    (dest / "runtime.json").write_bytes(manifest)
    shutil.copyfile(kit_file, target / "kit.json")
    return hashlib.sha256(manifest).hexdigest()


def is_master(name):
    return name.endswith(".bin.e")


def android_bundle(companion_apk, target):
    with zipfile.ZipFile(companion_apk) as source, zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as out:
        for name in source.namelist():
            wanted = (
                name == "AndroidManifest.xml"
                or re.fullmatch(r"classes\d*\.dex", name)
                or name.startswith(("lib/arm64-v8a/", "assets/chaquopy/", "assets/lunar/"))
            )
            if wanted and not is_master(name):
                # The same bundle is built for both local rehearsal and Pages.
                # ZipInfo keeps the build machine's wall clock out of the archive.
                out.writestr(zipfile.ZipInfo(name), source.read(name), compress_type=zipfile.ZIP_DEFLATED)


def folder_bundle(folder, target, prefix=""):
    folder = Path(folder)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as out:
        for path in sorted(folder.rglob("*")):
            if path.is_file() and not is_master(path.name):
                out.write(path, prefix + str(path.relative_to(folder)))


def notice_bundle(source, folder, part_size=NOTICE_PART_SIZE):
    """Publish the archive in bounded files, keeping its original ZIP bytes."""
    source, folder = Path(source), Path(folder)
    if not 0 < part_size <= PAGES_LIMIT:
        raise ValueError("Notice parts must fit GitHub Pages' file limit")
    with zipfile.ZipFile(source) as archive:
        if any(is_master(name) for name in archive.namelist()):
            raise SystemExit("The notice pack contains master data")
    folder.mkdir(parents=True, exist_ok=True)
    size = source.stat().st_size
    parts = []
    digest = hashlib.sha256()
    with source.open("rb") as stream:
        while chunk := stream.read(part_size):
            name = "notices.zip" if size <= part_size else f"notices.zip.{len(parts) + 1:03d}"
            (folder / name).write_bytes(chunk)
            digest.update(chunk)
            parts.append(name)
    # The Linux launcher's update checks the pack it puts together against this digest.
    (folder / "notices.json").write_text(json.dumps({"parts": parts, "size": size, "sha256": digest.hexdigest()}))
    return {"size": size, "sha256": digest.hexdigest()}


def site_notices(source, out, metadata):
    """Use the site's shared notice parts for both Switch editions."""
    pins = [entry["switchRelease"]["noticePack"] for entry in (metadata, metadata.get("jp", {}))
            if "noticePack" in entry.get("switchRelease", {})]
    if metadata.get("switchOnly") and not pins:
        return  # Legacy templates have no notice slot.
    if not source.is_file():
        raise ValueError("Prepare the notice pack with scripts/notices.py or supply --notices")
    pack = notice_bundle(source, out / "bundles")
    if any(pin != pack for pin in pins):
        raise ValueError("The notice pack does not match the Switch player")


def check_output(out, *, pages=False):
    total = 0
    for path in out.rglob("*"):
        if not path.is_file():
            continue
        size = path.stat().st_size
        if size > PAGES_LIMIT:
            raise SystemExit(f"{path.name} is over GitHub Pages' 100 MB limit")
        if path.suffix.lower() == ".zip":
            with zipfile.ZipFile(path) as bundle:
                if any(is_master(n) for n in bundle.namelist()):
                    raise SystemExit(f"{path.name} contains master data")
        total += size
    if pages and total > PAGES_SITE_LIMIT:
        raise ValueError(f"The site exceeds the Pages size limit ({total:,} bytes)")
    return total


def pyodide_wheel(directory, package, entry):
    name = entry["file_name"]
    if not re.fullmatch(package + r"-[A-Za-z0-9_.+-]+\.whl", name) or entry.get("depends"):
        raise ValueError(f"Invalid or incomplete Pyodide wheel for {package}")
    path = (directory / name).resolve(strict=True)
    if path.parent != directory.resolve() or path.stat().st_size > PAGES_LIMIT:
        raise ValueError(f"Invalid Pyodide wheel for {package}")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != entry["sha256"]:
            raise ValueError(f"Pyodide checksum mismatch for {package}")
    return path


def mobile_python(out, mirror):
    """Serve mobile builds from the checked desktop runtime, including the font patcher's wheel."""
    target = out / "windows/pyodide"
    packages = json.loads((target / "pyodide-lock.json").read_bytes())["packages"]
    for package in ("lz4", "msgpack", "pycryptodome"):
        pyodide_wheel(target, package, packages[package])
    font = packages["fonttools"]
    wheel = pyodide_wheel(mirror, "fonttools", font)
    shutil.copyfile(wheel, target / font["file_name"])


def switch_master_tools(out, source, pyodide, regions, version, *, share_windows=False):
    """Share one offline worker between editions, using the current patcher's fingerprints."""
    release = json.loads((source / "bunker.lock.json").read_bytes())["bunker"]["release"]
    if release != "v" + version:
        raise ValueError(f"Switch source expects Bunker {release}")
    reincomp = (source / "launcher/VERSION").read_text().strip()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", reincomp):
        raise ValueError("Invalid reincomp release version")
    game = json.loads((source / "game/regions.json").read_bytes())
    profiles = {}
    for region in regions:
        profile = game[region]
        if (profile["apkSHA256"] != DESKTOP_APKS[region]
                or (profile["masterName"], profile["masterSHA256"]) != DESKTOP_MASTERS[region]):
            raise ValueError(f"Switch source expects a different {region} APK or master")
        pins = {key: profile[key] for key in ("patchedMasterSHA256", "masterTablesSHA256")}
        if not all(isinstance(pin, str) and re.fullmatch(r"[0-9a-f]{64}", pin) for pin in pins.values()):
            raise ValueError(f"Missing checksums for the patched {region} master")
        profiles[region] = pins

    files = {"patch_masterdata.py": ROOT / "app/patcher/patch_masterdata.py"}
    for name in ("master-worker.js", "master_digest.py"):
        files[name] = source / "recompiler/web" / name
    # Copy the same files as recompiler/web/assemble_kit.py. Never publish the
    # whole directory. A local Pyodide mirror may contain unrelated packages.
    for name in ("pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm", "pyodide-lock.json", "python_stdlib.zip"):
        files["pyodide/" + name] = pyodide / name
    packages = json.loads((pyodide / "pyodide-lock.json").read_bytes())["packages"]
    for package in ("lz4", "msgpack", "pycryptodome"):
        entry = packages[package]
        files["pyodide/" + entry["file_name"]] = pyodide_wheel(pyodide, package, entry)

    # The main Pages site already serves Pyodide for Windows. Only reuse the
    # worker if its patch, digest code and every dependency match this checkout.
    # Older desktop kits must keep their own version of the patch.
    if share_windows and all((out / "windows" / name).is_file()
                             and (out / "windows" / name).read_bytes() == path.read_bytes()
                             for name, path in files.items()):
        for pins in profiles.values():
            pins["sharedWorker"] = True
    else:
        target = out / "switch/master"
        (target / "pyodide").mkdir(parents=True)
        for name, path in files.items():
            shutil.copyfile(path, target / name)
    return reincomp, profiles


def switch_site(out, inputs, *, emulator=False, source=None, pyodide=None, notices=None):
    """Build just the Switch page and the existing browser master-data tools."""
    if not inputs:
        raise ValueError("Supply at least one Switch runtime")
    if bool(source) != bool(pyodide):
        raise ValueError("Supply --switch-source and --switch-pyodide together")
    if source and any(kit for kit, _ in inputs.values()):
        raise ValueError("Choose either the current Switch source or Windows browser kits")
    if out.exists() and any(out.iterdir()):
        raise ValueError("Choose an empty directory for the Switch builder")
    out.mkdir(parents=True, exist_ok=True)
    version = (ROOT / "VERSION").read_text().strip()
    metadata = {"version": version, "switchOnly": True, "emulator": emulator}
    if source:
        reincomp, profiles = switch_master_tools(out, source, pyodide, inputs, version)
    for region, (kit, runtime) in inputs.items():
        if not (source or kit) or not runtime:
            raise ValueError(f"Supply the matching {region} Switch runtime and browser kit")
        if not source:
            target = out / ("windows-jp" if region == "jp" else "windows")
            reincomp = windows_bundle(kit, target, version, region, master_only=True)
            if not all((target / name).is_file() for name in ["compiler.mjs", "master-worker.js", "patch_masterdata.py",
                                                              "master_digest.py", "pyodide/pyodide.js"]):
                raise ValueError("The kit has no browser master-data tools")
        release = metadata if region == "global" else metadata.setdefault("jp", {})
        release["reincompVersion"] = reincomp
        release["switchRelease"] = switch_release(out, runtime, region, emulator=emulator)
        if source:
            release["switchRelease"]["master"] = profiles[region]
    if "global" in inputs and "jp" in inputs and metadata["reincompVersion"] != metadata["jp"]["reincompVersion"]:
        raise ValueError("Global and Japanese kits must match the same re[in]comp release")
    site_notices(notices or ROOT / "inputs/bunker-notices.zip", out, metadata)
    for name in ("index.html", "app_identity.js", "app.js", "desktop-inputs.js", "game-apk.js",
                 "switch-worker.js", "switch-nro.mjs"):
        shutil.copy2(ROOT / "web" / name, out / name)
    (out / "version.json").write_text(json.dumps(metadata))
    return check_output(out)


def check_pages_targets(metadata):
    """Both projects must be ready before replacing the public builder."""
    if metadata.get("switchOnly") or not metadata.get("jp", {}).get("separateSite"):
        raise ValueError("Publish the full builder with its separate Japanese project")
    if metadata.get("windowsLocal") != metadata["jp"].get("windowsLocal"):
        raise ValueError("Both Windows editions must share the same compiler tools")
    for region, release in (("global", metadata), ("jp", metadata["jp"])):
        if not (release.get("windows") and release.get("windowsRuntime") and release.get("linuxRelease")):
            raise ValueError(f"Missing {region} Windows or Linux release")
        pin = check_switch_release(release.get("switchRelease"), region)
        if pin["format"] != 3:
            raise ValueError(f"Missing compressed {region} Switch template")
        if region not in metadata.get("switchProfiles", {}):
            raise ValueError(f"Missing {region} Switch master-data profile")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--companion-apk", type=Path, help="android/app build output")
    p.add_argument("--framework", type=Path, help="LunarTear.framework from ios/tools/build_framework.sh")
    p.add_argument("--python", type=Path, help="Output of ios/tools/build_python.py")
    p.add_argument("--output", type=Path, help="Defaults to .build/site or .build/private-site for a prepared runtime")
    p.add_argument("--windows-kit", type=Path, help="Public Windows browser compiler bundle from re[in]comp")
    p.add_argument("--windows-runtime", type=Path, help="Include a matching precompiled game runtime in the output site")
    p.add_argument("--windows-first-launch", action="store_true", help="Explicitly build a Global site for compilation by the downloaded EXE")
    p.add_argument("--linux-release", type=Path, help="Enable the Linux build using a verified native release pin")
    p.add_argument("--windows-jp-kit", type=Path, help="Japanese 3.7.1 desktop kit from re[in]comp")
    p.add_argument("--windows-jp-runtime", type=Path, help="Prepared Windows runtime for the Japanese kit")
    p.add_argument("--windows-jp-first-launch", action="store_true", help="Explicitly build a Japanese site for compilation by the downloaded EXE")
    p.add_argument("--linux-jp-release", type=Path, help="Native Japanese Linux release pin")
    p.add_argument("--switch-runtime", type=Path, help="Global Switch NRO template without game data")
    p.add_argument("--switch-companion", action="store_true", help="Use the Global template hosted beside the JP template")
    p.add_argument("--switch-jp-runtime", type=Path, help="Japanese Switch NRO template without game data")
    p.add_argument("--switch-only", action="store_true", help="Build a standalone Switch site with matching browser kits")
    p.add_argument("--pages", action="store_true", help="Build and check both regions for all five published platforms")
    p.add_argument("--switch-emulator", action="store_true", help="Use emulator templates for a local Switch-only site")
    p.add_argument("--switch-source", type=Path, help="Matching reincomp checkout with the Switch master-data profiles")
    p.add_argument("--switch-pyodide", type=Path, help="Local Pyodide directory for --switch-source")
    p.add_argument("--jp-output", type=Path, help="Stage JP separately for the same-origin /reincomp/ project site")
    p.add_argument("--jp-companion", type=Path, help="Verified desktop-jp.json of the published /reincomp/ site")
    p.add_argument("--notices", type=Path, default=ROOT / "inputs/bunker-notices.zip", help="Pinned notice pack (scripts/notices.py)")
    args = p.parse_args()
    local_kit = ROOT / ".build/windows-kit"
    if args.windows_kit is None and not args.switch_source and (local_kit / "kit.json").is_file():
        args.windows_kit = local_kit
    if args.pages and (args.switch_only or not (args.jp_output or args.jp_companion)):
        p.error("--pages needs the full site and a separate Japanese project")
    if args.switch_companion and not args.pages:
        p.error("--switch-companion requires --pages")
    if args.switch_only:
        out = (args.output or ROOT / ".build/switch-site").resolve()
        inputs = {}
        if args.switch_runtime:
            inputs["global"] = args.windows_kit, args.switch_runtime
        if args.switch_jp_runtime:
            inputs["jp"] = args.windows_jp_kit, args.switch_jp_runtime
        try:
            total = switch_site(out, inputs, emulator=args.switch_emulator,
                                source=args.switch_source, pyodide=args.switch_pyodide, notices=args.notices)
        except (KeyError, OSError, ValueError) as error:
            p.error(str(error))
        print(f"Switch builder ready at {out} ({total / 1048576:.0f} MB)")
        return
    if args.switch_emulator:
        p.error("--switch-emulator is only available with --switch-only")
    if args.switch_pyodide:
        p.error("--switch-pyodide is only needed with --switch-only")
    if args.pages and not (args.switch_source and args.switch_runtime):
        p.error("--pages requires --switch-source and --switch-runtime")
    if args.switch_source and not (args.switch_runtime or args.switch_jp_runtime):
        p.error("--switch-source needs a Switch template")
    if not all((args.companion_apk, args.framework, args.python)):
        p.error("The full site requires --companion-apk, --framework and --python")
    if (args.switch_runtime and not args.windows_kit) or (args.switch_jp_runtime and not args.windows_jp_kit):
        p.error("A Switch runtime requires its matching Windows browser kit for master data")
    if not args.notices.is_file():
        p.error("The notice pack is missing. Run uv run python scripts/notices.py before building the site.")
    if args.windows_first_launch and (not args.windows_kit or args.windows_runtime):
        p.error("--windows-first-launch requires --windows-kit and cannot be combined with --windows-runtime")
    if args.windows_jp_first_launch and (not args.windows_jp_kit or args.windows_jp_runtime):
        p.error("--windows-jp-first-launch requires --windows-jp-kit and cannot be combined with --windows-jp-runtime")
    if (args.windows_runtime or args.linux_release) and not args.windows_kit:
        p.error("--windows-runtime and --linux-release require --windows-kit")
    if (args.windows_jp_runtime or args.linux_jp_release) and not args.windows_jp_kit:
        p.error("--windows-jp-runtime and --linux-jp-release require --windows-jp-kit")
    if args.jp_companion and args.windows_jp_kit:
        p.error("Choose either a published JP site or a local JP kit")
    prepared = args.windows_runtime or args.windows_jp_runtime
    default_output = ROOT / (".build/private-site" if prepared else ".build/site")
    out = (args.output or default_output).resolve()
    jp_out = out
    if args.jp_output:
        jp_out = args.jp_output.resolve()
        if not args.windows_jp_kit or jp_out.is_relative_to(out) or out.is_relative_to(jp_out):
            p.error("--jp-output needs a JP kit and a separate destination for the /reincomp/ project")
        if jp_out.exists() and any(jp_out.iterdir()):
            p.error("Choose an empty --jp-output directory")
    inputs = (
        args.windows_kit,
        args.windows_runtime,
        args.windows_jp_kit,
        args.windows_jp_runtime,
        args.linux_release,
        args.linux_jp_release,
        args.switch_runtime,
        args.switch_jp_runtime,
        args.switch_source,
        args.jp_companion,
        args.companion_apk,
        args.framework,
        args.python,
        args.notices,
    )
    if any(src and (src.resolve().is_relative_to(dest) or dest.is_relative_to(src.resolve())) for src in inputs for dest in {out, jp_out}):
        p.error("Choose a site output outside the source kit and runtime directories")
    shutil.rmtree(out, ignore_errors=True)
    (out / "bundles").mkdir(parents=True)
    for name in (
        "index.html",
        "app_identity.js",
        "app.js",
        "worker.js",
        "windows-worker.js",
        "desktop-inputs.js",
        "game-apk.js",
        "linux-worker.js",
        "linux-play.sh",
        "switch-worker.js",
        "switch-nro.mjs",
    ):
        shutil.copy2(ROOT / "web" / name, out / name)
    shutil.copytree(ROOT / "web/originals", out / "originals", ignore=shutil.ignore_patterns("*.py", "__pycache__"))
    shutil.copy2(ROOT / "web/signing/bunker-key.p12", out / "bunker-key.p12")
    for name in PYTHON:
        target = out / "py" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / SOURCES.get(name, name), target)
    (out / "py/manifest.json").write_text(json.dumps(PYTHON))
    android_bundle(args.companion_apk, out / "bundles/android.zip")
    # The version this site builds, shown in the page header.
    with zipfile.ZipFile(args.companion_apk) as companion:
        version = companion.read("assets/lunar/bunker-version.txt").decode().strip()
    metadata = {"version": version, "windows": bool(args.windows_kit)}
    try:
        if args.windows_kit:
            metadata.update(desktop_release(out, version, args.windows_kit, args.windows_runtime, args.linux_release,
                                            first_launch=args.windows_first_launch, pages=args.pages))
            if args.switch_runtime:
                destination = out
                if args.switch_companion:
                    # In a local rehearsal we build both sites. In CI the companion is already live.
                    destination = jp_out if args.jp_output else None
                    metadata["switchCompanion"] = True
                metadata["switchRelease"] = switch_release(
                    destination, args.switch_runtime, pages=args.pages,
                    versions=(version, metadata["reincompVersion"]) if args.pages else None)
        if args.jp_companion:
            metadata["jp"] = published_jp(json.loads(args.jp_companion.read_bytes()), metadata)
        if args.windows_jp_kit:
            metadata["jp"] = desktop_release(jp_out, version, args.windows_jp_kit, args.windows_jp_runtime,
                                             args.linux_jp_release, "jp", first_launch=args.windows_jp_first_launch, pages=args.pages)
            if args.switch_jp_runtime:
                metadata["jp"]["switchRelease"] = switch_release(
                    jp_out, args.switch_jp_runtime, "jp", pages=args.pages,
                    versions=(version, metadata["jp"]["reincompVersion"]) if args.pages else None)
            if args.windows_kit and metadata.get("reincompVersion") != metadata["jp"].get("reincompVersion"):
                raise ValueError("Global and Japanese kits must match the same re[in]comp release")
            if args.jp_output:
                metadata["jp"]["separateSite"] = True
                notice_bundle(args.notices, jp_out / "bundles")
        if args.switch_source:
            regions = [key for key, entry in (("global", metadata), ("jp", metadata.get("jp", {})))
                       if entry.get("switchRelease")]
            kit = args.windows_kit or args.windows_jp_kit
            reincomp, profiles = switch_master_tools(out, args.switch_source, kit / "pyodide", regions, version,
                                                      share_windows=args.pages)
            if reincomp != metadata.get("reincompVersion", metadata.get("jp", {}).get("reincompVersion")):
                raise ValueError("The Switch source and desktop kits target different releases")
            metadata["switchProfiles"] = profiles
        if args.pages:
            check_pages_targets(metadata)
            mobile_python(out, args.windows_kit / "pyodide")
            metadata["localMobilePython"] = True
    except (KeyError, OSError, ValueError) as error:
        p.error(str(error))
    (out / "version.json").write_text(json.dumps(metadata, sort_keys=args.pages))
    folder_bundle(args.framework, out / "bundles/ios-framework.zip", "LunarTear.framework/")
    folder_bundle(args.python, out / "bundles/ios-python.zip")
    site_notices(args.notices, out, metadata)
    total = check_output(out, pages=args.pages)
    if args.jp_output:
        jp_size = check_output(jp_out, pages=args.pages)
        print(f"Japanese desktop files ready: {jp_out} ({jp_size / 1048576:.0f} MB)")
    base = out.parent if args.jp_output or args.jp_companion else out
    print(f"Site ready: {out} ({total / 1048576:.0f} MB). Test with: uv run python -m http.server -d {base}")


if __name__ == "__main__":
    main()
