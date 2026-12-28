"""The Switch builder only publishes game-free templates of the right type."""
import hashlib
import struct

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
    assert pin == dict(region=region, format=1, size=runtime.stat().st_size,
                       sha256=hashlib.sha256(runtime.read_bytes()).hexdigest())
    assert (site / "switch" / f"{region}.nro").read_bytes() == runtime.read_bytes()
    with pytest.raises(ValueError):
        build_site.switch_release(site, runtime, region, emulator=not emulator)
    with pytest.raises(ValueError):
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
    with pytest.raises(ValueError):
        build_site.switch_release(tmp_path, runtime)
    assert not (tmp_path / "switch").exists()


@pytest.mark.parametrize("change", [{"size": 1}, {"region": "jp"}, {"format": 7}, {"sha256": "a" * 63}])
def test_invalid_pin(change):
    pin = dict(region="global", format=1, size=65536, sha256="c" * 64)
    with pytest.raises(ValueError):
        build_site.check_switch_release({**pin, **change}, "global")


def web_template(path, *, filled=False):
    """A minimal RomFS with the normal packed file table and input markers."""
    data = bytearray(template(path).read_bytes())
    files = {
        "base.apk": b"game" if filled else b"BUNKER_NX_INPUT/base.apk\n",
        "master.bin": b"BUNKER_NX_INPUT/master.bin\n",
        "region.txt": b"BUNKER_NX_INPUT/region.txt\n",
        "bootstrap.py": b"# bootstrap",
        "stdlib.zip": b"pyc",
        "packages.bin": b"modules",
        "resource-setup.html": b"<html>Original launcher</html>",
    }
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
    with pytest.raises(ValueError):
        build_site.switch_release(tmp_path, file)
    assert not (tmp_path / "switch").exists()


def test_web_template_parts_and_pin(tmp_path, monkeypatch):
    source = web_template(tmp_path / "web.nro")
    monkeypatch.setattr(build_site, "SWITCH_PART", 10240)
    pin = build_site.switch_release(tmp_path, source)
    parts = [path.read_bytes() for path in sorted((tmp_path / "switch").glob("global.nro.*"))]
    assert len(parts) > 1
    assert b"".join(parts) == source.read_bytes()
    assert pin["format"] == 2
    assert pin["sha256"] == hashlib.sha256(b"".join(parts)).hexdigest()
