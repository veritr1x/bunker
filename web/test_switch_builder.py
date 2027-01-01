"""The Switch builder only publishes game-free templates of the right type."""

import gzip
import hashlib
import json
import shutil
import struct
import subprocess
import zipfile
from pathlib import Path

import build_site
import pytest


def template(path, region="global", kind="device"):
    data = bytearray(4096)
    struct.pack_into("<4sII", data, 16, b"NRO0", 0, len(data))
    marker = f"BUNKER_NX_RUNTIME/1/{region}/{kind}\0".encode()
    data[512 : 512 + len(marker)] = marker
    data += struct.pack("<4sI6Q", b"ASET", 0, 56, 4, 60, 0x4000, 0, 0)
    data += bytes(0x4004)
    path.write_bytes(data)
    return path


@pytest.mark.parametrize("region", ["global", "jp"])
@pytest.mark.parametrize("emulator", [False, True])
def test_switch_runtime_pin(tmp_path, region, emulator):
    runtime = template(tmp_path / "player.nro", region, "emu" if emulator else "device")
    site = tmp_path / "out"
    pin = build_site.switch_release(site, runtime, region, emulator=emulator)
    assert pin == {
        "region": region,
        "format": 1,
        "size": runtime.stat().st_size,
        "sha256": hashlib.sha256(runtime.read_bytes()).hexdigest(),
    }
    assert (site / "switch" / f"{region}.nro").read_bytes() == runtime.read_bytes()
    with pytest.raises(ValueError, match=r"Switch (emu|device) runtime"):
        build_site.switch_release(site, runtime, region, emulator=not emulator)
    with pytest.raises(ValueError, match=r"Switch (emu|device) runtime"):
        build_site.switch_release(site, runtime, "jp" if region == "global" else "global", emulator=emulator)


@pytest.mark.parametrize("offset", [16, 24, 4096, 4100, 4104, 4120, 4128, 4136, 4144, -1])
def test_no_malformed_or_bundled_runtime(tmp_path, offset):
    runtime = template(tmp_path / "player.nro")
    data = bytearray(runtime.read_bytes())
    if offset < 0:
        data += b"romfs"
    else:
        data[offset] ^= 1
    runtime.write_bytes(data)
    with pytest.raises(ValueError, match=r"Switch (NRO header|runtime without game data)"):
        build_site.switch_release(tmp_path, runtime)
    assert not (tmp_path / "switch").exists()


@pytest.mark.parametrize("change", [{"size": 1}, {"region": "jp"}, {"format": 7}, {"sha256": "a" * 63}])
def test_invalid_pin(change):
    pin = {"region": "global", "format": 1, "size": 65536, "sha256": "c" * 64}
    with pytest.raises(ValueError, match="must match the game region"):
        build_site.check_switch_release({**pin, **change}, "global")


def web_template(path, *, filled=False, original=None, player=b"1.13.0", region="global", notices=None):
    """A minimal RomFS with the normal packed file table and input markers."""
    data = bytearray(template(path, region).read_bytes())
    files = {
        "base.apk": b"game" if filled else b"BUNKER_NX_INPUT/base.apk\n",
        "master.bin": b"BUNKER_NX_INPUT/master.bin\n",
        "region.txt": b"BUNKER_NX_INPUT/region.txt\n",
        "bootstrap.py": b"# bootstrap",
        "stdlib.zip": b"pyc",
        "packages.bin": b"modules",
        "resource-setup.html": b"<html>Original launcher</html>",
        "bunker.txt": b"2.14.0",
        "player.txt": player,
    }
    if original is not None:
        files["original-master.bin.e"] = original
    if notices is not None:
        files["notices.zip"] = b"BUNKER_NX_INPUT/notices.zip\n"
        files["notice-pack.json"] = json.dumps({"size": len(notices), "sha256": hashlib.sha256(notices).hexdigest()}).encode()
    image = bytearray(512)
    table = bytearray()
    end = 0xFFFFFFFF
    for index, (name, contents) in enumerate(files.items()):
        image.extend(bytes(-len(image) % 16))
        tag = name.encode()
        after = len(table) + 32 + ((len(tag) + 3) & ~3)
        sibling = after if index + 1 < len(files) else end
        table += struct.pack("<IIQQII", 0, sibling, len(image) - 512, len(contents), end, len(tag))
        table += tag + bytes(-len(tag) % 4)
        image += contents
    image += bytes(-len(image) % 4)
    offset = len(image)
    image += struct.pack("<12I", 0, end, end, 0, end, end, 0, end, 0, end, end, end)
    struct.pack_into("<10Q", image, 0, 80, offset, 12, offset + 12, 24, offset + 36, 12, offset + 48, len(table), 512)
    image += table
    struct.pack_into("<QQ", data, 4096 + 40, len(data) - 4096, len(image))
    path.write_bytes(data + image)
    return path


@pytest.mark.parametrize("damage", ["filled", "size", "table", "missing", "end"])
def test_web_template_rejects_game_and_invalid_metadata(tmp_path, damage):
    file = web_template(tmp_path / "web.nro", filled=damage == "filled")
    data = bytearray(file.read_bytes())
    rom = 4096 + struct.unpack_from("<Q", data, 4096 + 40)[0]
    if damage == "size":
        data[4096 + 48] ^= 1
    if damage == "table":
        data[rom + 56] ^= 1
    if damage == "missing":
        data[data.index(b"stdlib.zip")] ^= 1
    if damage == "end":
        data[-1] ^= 1
    file.write_bytes(data)
    with pytest.raises(ValueError, match=r"Switch (web )?runtime without game data"):
        build_site.switch_release(tmp_path, file)
    assert not (tmp_path / "switch").exists()


@pytest.mark.parametrize("original", [None, b"private game data", b"BUNKER_NX_INPUT/original-master.bin.e\n"])
def test_web_template_original_master_slot(tmp_path, original):
    path = web_template(tmp_path / "web.nro", original=original, player=b"1.16.0")
    versions = ("2.14.0", "1.16.0")
    if original == b"BUNKER_NX_INPUT/original-master.bin.e\n":
        build_site.switch_release(tmp_path, path, pages=True, versions=versions)
    else:
        with pytest.raises(ValueError, match="without game data"):
            build_site.switch_release(tmp_path, path, pages=True, versions=versions)
        assert not (tmp_path / "switch").exists()


@pytest.mark.parametrize("region", ["global", "jp"])
@pytest.mark.skipif(not shutil.which("node"), reason="requires Node.js")
def test_switch_romfs_keeps_both_masters_and_verifies_notices(tmp_path, region):
    template_file = web_template(
        tmp_path / "empty.nro", original=b"BUNKER_NX_INPUT/original-master.bin.e\n", region=region, notices=b"notices"
    )
    script = """
        import assert from "node:assert/strict";
        import fs from "node:fs";
        import {buildSwitchNro} from "./switch-nro.mjs";

        const template = new Blob([fs.readFileSync(process.argv[1])]);
        const apk = new Blob(["local APK"]);
        const patched = new Blob(["patched master"]);
        const original = new Blob(["original input"]);
        const region = process.argv[3], notices = new Blob(["notices"]);
        await assert.rejects(buildSwitchNro(template, apk, patched, region), /Missing original-master/);
        await assert.rejects(buildSwitchNro(template, apk, patched, region, original), /Missing notices/);
        await assert.rejects(buildSwitchNro(template, apk, patched, region, original, new Blob(["corrupt"])), /verification failed/);
        const {blob} = await buildSwitchNro(template, apk, patched, region, original, notices);
        await assert.rejects(buildSwitchNro(blob, apk, patched, region, original, notices), /already filled/);
        fs.writeFileSync(process.argv[2], Buffer.from(await blob.arrayBuffer()));
    """
    filled = tmp_path / "filled.nro"
    subprocess.run(  # noqa: S603 - fixed module code with two temporary fixture paths
        [shutil.which("node"), "--input-type=module", "-e", script, template_file, filled, region], cwd=Path(__file__).parent, check=True
    )
    data = filled.read_bytes()
    rom = 4096 + struct.unpack_from("<Q", data, 4096 + 40)[0]
    header = struct.unpack_from("<10Q", data, rom)
    cursor = rom + header[7]
    files = {}
    while cursor < len(data):
        parent, _, offset, size, _, length = struct.unpack_from("<IIQQII", data, cursor)
        assert not parent
        name = data[cursor + 32 : cursor + 32 + length].decode()
        start = rom + header[9] + offset
        files[name] = data[start : start + size]
        cursor += 32 + ((length + 3) & ~3)
    assert files["master.bin"] == b"patched master"
    assert files["original-master.bin.e"] == b"original input"
    assert files["notices.zip"] == b"notices"
    assert files["region.txt"] == (region + "\n").encode()
    with pytest.raises(ValueError, match="without game data"):
        build_site.switch_release(tmp_path, filled)


@pytest.mark.parametrize("damage", ["missing", "filled", "unpaired", "bad-hash", "empty"])
def test_published_template_requires_an_empty_pinned_notice_slot(tmp_path, damage):
    path = web_template(
        tmp_path / "web.nro",
        original=b"BUNKER_NX_INPUT/original-master.bin.e\n",
        player=b"1.17.1",
        notices=None if damage == "missing" else b"pack",
    )
    data = path.read_bytes()
    if damage == "filled":
        data = data.replace(b"BUNKER_NX_INPUT/notices.zip", b"XUNKER_NX_INPUT/notices.zip")
    if damage == "unpaired":
        data = data.replace(b"notice-pack.json", b"broken-pack.json")
    if damage == "bad-hash":
        data = data.replace(hashlib.sha256(b"pack").hexdigest().encode(), b"z" * 64)
    if damage == "empty":
        data = data.replace(b'"size": 4', b'"size": 0')
    path.write_bytes(data)
    message = "Invalid Switch notice pack" if damage in ("bad-hash", "empty") else "without game data"
    with pytest.raises(ValueError, match=message):
        build_site.switch_release(tmp_path, path, pages=True, versions=("2.14.0", "1.17.1"))
    assert not (tmp_path / "switch").exists()


def test_switch_only_shares_one_pinned_archive(tmp_path, offline_tools):
    source, mirror = offline_tools
    pack = tmp_path / "notices.zip"
    with zipfile.ZipFile(pack, "w") as archive:
        archive.writestr("notices.json", b"{}")
    image = pack.read_bytes()
    inputs = {r: (None, web_template(tmp_path / (r + ".nro"), region=r, notices=image)) for r in ("global", "jp")}
    out = tmp_path / "site"
    build_site.switch_site(out, inputs, source=source, pyodide=mirror, notices=pack)
    info = json.loads((out / "version.json").read_bytes())
    for release in (info, info["jp"]):
        assert release["switchRelease"]["noticePack"] == {"size": len(image), "sha256": hashlib.sha256(image).hexdigest()}
    assert (out / "bundles/notices.zip").read_bytes() == image
    assert len(list(out.rglob("notices.zip"))) == 1
    with zipfile.ZipFile(pack, "w") as archive:
        archive.writestr("notices.json", b"[]")
    with pytest.raises(ValueError, match="does not match the Switch player"):
        build_site.switch_site(tmp_path / "wrong", inputs, source=source, pyodide=mirror, notices=pack)


def test_web_template_parts_and_pin(tmp_path, monkeypatch):
    source = web_template(tmp_path / "web.nro")
    monkeypatch.setattr(build_site, "SWITCH_PART", 10240)
    pin = build_site.switch_release(tmp_path, source)
    parts = [path.read_bytes() for path in sorted((tmp_path / "switch").glob("global.nro.*"))]
    assert len(parts) > 1
    assert b"".join(parts) == source.read_bytes()
    assert pin["format"] == 2
    assert pin["sha256"] == hashlib.sha256(b"".join(parts)).hexdigest()


def test_public_template_is_verified_before_and_after_compression(tmp_path, monkeypatch):
    template_file = web_template(tmp_path / "web.nro")
    site = tmp_path / "site"
    versions = ("2.14.0", "1.13.0")
    for bad in (("2.0.0", "1.13.0"), ("2.14.0", "1.0.0")):
        with pytest.raises(ValueError, match="another"):
            build_site.switch_release(site, template_file, pages=True, versions=bad)
    with pytest.raises(ValueError, match="console"):
        build_site.switch_release(site, template(tmp_path / "old.nro"), pages=True)
    with pytest.raises(ValueError, match=r"Switch (web )?runtime without game data"):
        build_site.switch_release(site, web_template(tmp_path / "game.nro", filled=True), pages=True)
    assert not site.exists()
    hosted = build_site.switch_release(None, template_file, pages=True, versions=versions)
    with pytest.raises(ValueError, match="another"):
        build_site.switch_release(None, template_file, pages=True, versions=("2.14.0", "1.1.0"))
    pin = build_site.switch_release(site, template_file, pages=True, versions=versions)
    assert hosted == pin
    packed = site / "switch/global.nro.pack"
    raw = gzip.decompress(packed.read_bytes())
    assert raw == template_file.read_bytes()
    assert pin == {"format": 3, "region": "global", "size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    monkeypatch.setattr(build_site, "PAGES_SITE_LIMIT", packed.stat().st_size - 1)
    with pytest.raises(ValueError, match="size limit"):
        build_site.check_output(site, pages=True)
    assert build_site.check_output(site) == packed.stat().st_size


@pytest.mark.parametrize("region", ["global", "jp"])
@pytest.mark.parametrize("missing", ["windowsRuntime", "linuxRelease", "switchRelease", "master"])
def test_publish_requires_every_player_in_both_regions(region, missing):
    def release(name):
        pin = {"region": name, "format": 3, "size": 10000, "sha256": "a" * 64}
        return {"windows": True, "windowsRuntime": "b" * 64, "linuxRelease": {"size": 100}, "switchRelease": pin}

    info = dict(**release("global"), jp=dict(**release("jp"), separateSite=True), switchProfiles={"global": {}, "jp": {}})
    build_site.check_pages_targets(info)
    if missing == "master":
        del info["switchProfiles"][region]
    else:
        del (info if region == "global" else info["jp"])[missing]
    with pytest.raises(ValueError, match=r"Windows or Linux release|must match the game region|master-data profile"):
        build_site.check_pages_targets(info)


@pytest.fixture
def offline_tools(tmp_path, monkeypatch):
    """A prepared checkout, two edition profiles and a tiny Pyodide mirror."""
    root = tmp_path / "bunker"
    monkeypatch.setattr(build_site, "ROOT", root)
    (root / "app/patcher").mkdir(parents=True)
    (root / "app/patcher/patch_masterdata.py").write_text("current patch")
    (root / "VERSION").write_text("2.14.0")
    (root / "web").mkdir()
    for name in ("index.html", "app_identity.js", "app.js", "desktop-inputs.js", "game-apk.js", "switch-worker.js", "switch-nro.mjs"):
        (root / "web" / name).write_text(name)
    source = tmp_path / "reincomp"
    (source / "launcher").mkdir(parents=True)
    (source / "launcher/VERSION").write_text("1.13.0")
    (source / "bunker.lock.json").write_text(json.dumps({"bunker": {"release": "v2.14.0"}}))
    (source / "recompiler/web").mkdir(parents=True)
    for name in ("master-worker.js", "master_digest.py"):
        (source / "recompiler/web" / name).write_text(name)
    profiles = {}
    for region, apk in build_site.DESKTOP_APKS.items():
        name, master = build_site.DESKTOP_MASTERS[region]
        profiles[region] = {
            "apkSHA256": apk,
            "masterName": name,
            "masterSHA256": master,
            "patchedMasterSHA256": apk,
            "masterTablesSHA256": master,
        }
    (source / "game").mkdir()
    (source / "game/regions.json").write_text(json.dumps(profiles))
    mirror = tmp_path / "pyodide"
    mirror.mkdir()
    for name in ("pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm", "unrelated.apk"):
        (mirror / name).write_text(name)
    with zipfile.ZipFile(mirror / "python_stdlib.zip", "w") as lib:
        lib.writestr("os.py", "")
    packages = {}
    for name in ("lz4", "msgpack", "pycryptodome"):
        wheel = mirror / (name + "-1.0.whl")
        wheel.write_bytes(name.encode())
        packages[name] = {"file_name": wheel.name, "sha256": hashlib.sha256(wheel.read_bytes()).hexdigest()}
    (mirror / "pyodide-lock.json").write_text(json.dumps({"packages": packages}))
    return source, mirror


@pytest.mark.parametrize("regions", [("global",), ("jp",), ("global", "jp")])
def test_switch_site_from_checkout(tmp_path, offline_tools, regions):
    source, mirror = offline_tools
    out = tmp_path / "site"
    inputs = {r: (None, template(tmp_path / (r + ".nro"), r)) for r in regions}
    assert build_site.switch_site(out, inputs, source=source, pyodide=mirror) > 0
    metadata = json.loads((out / "version.json").read_bytes())
    for region in regions:
        pin = (metadata if region == "global" else metadata["jp"])["switchRelease"]
        assert pin["region"] == region
        assert pin["master"]["masterTablesSHA256"] == build_site.DESKTOP_MASTERS[region][1]
    assert len(list(out.rglob("pyodide.js"))) == 1
    assert not list(out.rglob("*.apk"))
    assert not list(out.rglob("compiler.mjs"))
    assert (out / "switch/master/patch_masterdata.py").read_text() == "current patch"


@pytest.mark.parametrize("changed", [None, "patch_masterdata.py", "master_digest.py", "master-worker.js", "pyodide/pyodide.asm.wasm"])
def test_pages_only_share_matching_master_worker(tmp_path, offline_tools, changed):
    source, mirror = offline_tools
    out = tmp_path / "site"
    args = out, source, mirror, ("global", "jp"), "2.14.0"
    build_site.switch_master_tools(*args)
    tools = out / "switch/master"
    tools.rename(out / "windows")
    if changed:
        (out / "windows" / changed).write_bytes(b"older kit")
    _, profiles = build_site.switch_master_tools(*args, share_windows=True)
    for region in ("global", "jp"):
        assert profiles[region].get("sharedWorker", False) is (changed is None)
    if changed:
        assert (tools / changed).read_bytes() != b"older kit"
        assert (out / "windows" / changed).read_bytes() == b"older kit"
    else:
        assert not tools.exists()


@pytest.mark.parametrize("damage", ["release", "apk", "master", "tables", "wheel", "path", "unpaired", "both"])
def test_switch_site_rejects_mismatched_tools(tmp_path, offline_tools, damage):
    source, mirror = offline_tools
    inputs = {"jp": (None, template(tmp_path / "jp.nro", "jp"))}
    if damage == "release":
        (source / "bunker.lock.json").write_text(json.dumps({"bunker": {"release": "v1.0.0"}}))
    elif damage in ("apk", "master", "tables"):
        path = source / "game/regions.json"
        profiles = json.loads(path.read_bytes())
        key = {"apk": "apkSHA256", "master": "masterSHA256", "tables": "masterTablesSHA256"}[damage]
        profiles["jp"][key] = "bad"
        path.write_text(json.dumps(profiles))
    elif damage == "wheel":
        (mirror / "lz4-1.0.whl").write_bytes(b"bad")
    elif damage == "path":
        path = mirror / "pyodide-lock.json"
        lock = json.loads(path.read_bytes())
        lock["packages"]["lz4"]["file_name"] = "../bad.whl"
        path.write_text(json.dumps(lock))
    elif damage == "unpaired":
        mirror = None
    else:
        inputs["jp"] = (tmp_path, inputs["jp"][1])
    with pytest.raises(
        ValueError,
        match=r"Switch source expects|checksums for the patched|Pyodide|Supply --switch-source|Choose either the current Switch source",
    ):
        build_site.switch_site(tmp_path / "site", inputs, source=source, pyodide=mirror)
