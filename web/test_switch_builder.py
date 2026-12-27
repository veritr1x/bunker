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
