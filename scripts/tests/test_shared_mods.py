"""Portable publishing and camera-v1 fixtures, after scripts/prepare.py."""

import io
import json
import struct
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
import shared_mods
from external_mods import activate, install_pack, scan
from external_mods.pages import Selection

# It starts its own server: scripts/unit_tests.py runs it outside the side-by-side processes.
pytestmark = pytest.mark.serial

PLATFORMS = ("android", "ios", "linux", "windows")


def camera_program(fov=63):
    # memory 1..16 pages, field(n) = n * 32. The command starts at offset 64.
    command = struct.pack("<II5f", 1, 0, 2, -2, 0, 0, fov)
    return (
        bytes.fromhex(
            "0061736d01000000 01060160017f017f 03020100 050401010110 "
            "071202066d656d6f72790200056669656c640000 0a09010700200041206c0b "
            "0b23010041c0000b1c"
        )
        + command
    )


class TestSharedMods:
    @pytest.fixture
    def pack(self, tmp_path):
        def make(program=None, **fields):
            path = tmp_path / "mod.zip"
            spec = dict(api=1, name="Test", id="test", author="Tests", version="1", **fields)
            with ZipFile(path, "w") as archive:
                if program is not None:
                    spec["cameraProgram"] = "camera.wasm"
                    archive.writestr("camera.wasm", program)
                archive.writestr("mod.json", json.dumps(spec))
            return path

        return make

    def test_camera_and_settings(self, tmp_path, pack):
        code = camera_program()
        path = pack(code, camera={"distance": 400}, effects={"realTimeBattles": True})
        records, catalog, targets = shared_mods.resolve([path], {}, tmp_path)
        assert len(catalog) == 1
        assert set(targets) == set(PLATFORMS)
        assert records[0]["effects"]["realTimeBattles"]
        for blobs in targets.values():
            digest = blobs["camera-v1.wasm"]
            assert (tmp_path / "blobs" / digest).read_bytes() == code

    def test_game_program_published_once_and_conflicts_rejected(self, tmp_path):
        paths = []
        for id_ in ("first", "second"):
            path = tmp_path / (id_ + ".zip")
            paths.append(path)
            spec = {"api": 1, "name": id_, "id": id_, "author": "Tests", "version": "1", "gameProgram": {"file": "game.wasm"}}
            with ZipFile(path, "w") as archive:
                archive.writestr("game.wasm", camera_program())
                archive.writestr("mod.json", json.dumps(spec))
        _, _, targets = shared_mods.resolve(paths[:1], {}, tmp_path)
        assert set(targets) == set(PLATFORMS)
        for blobs in targets.values():
            assert set(blobs) == {"game-v1.bin"}
            blob = tmp_path / "blobs" / blobs["game-v1.bin"]
            assert blob.read_bytes() == b"RGH1" + bytes(72) + camera_program()
        (tmp_path / "collision").mkdir()
        with pytest.raises(ValueError, match="both control"):
            shared_mods.resolve(paths, {}, tmp_path / "collision")

    def test_invalid_program(self, tmp_path, pack):
        with pytest.raises(ValueError, match="Truncated field data"):
            shared_mods.resolve([pack(b"native", camera={"distance": 400})], {}, tmp_path)

    def test_reject_platform_specific_tables(self, tmp_path, pack):
        path = pack(
            effects={"realTimeBattles": True},
            patches=[{"table": "m_test", "platforms": ["android"], "match": {"Id": 1}, "set": {"Value": 2}}],
        )
        with pytest.raises(ValueError, match="differ"):
            shared_mods.resolve([path], {}, tmp_path)

    @pytest.mark.parametrize("platform", PLATFORMS)
    def test_local_program_removed_on_disable(self, tmp_path, pack, platform, monkeypatch):
        path = pack(camera_program(), camera={"distance": 380})
        tools = tmp_path / platform / "tools"
        tools.mkdir(parents=True)
        config = SimpleNamespace(GAME_DB_PATH=tools / "game.db", DATA_DIR=tools)
        runtime = SimpleNamespace(write_json=lambda p, data: p.write_text(json.dumps(data)))
        with monkeypatch.context() as modules:
            lunar_base = SimpleNamespace(web=SimpleNamespace(config=config))
            modules.setitem(sys.modules, "lunar_base", lunar_base)
            modules.setitem(sys.modules, "lunar_base.web", lunar_base.web)
            modules.setitem(sys.modules, "android_runtime", runtime)
            install_pack(tools, io.BytesIO(path.read_bytes()), platform)
            mod, digest, _ = scan(tools, platform)[0]["test"]
            selection = Selection(id=mod.id, enabled=True, digest=digest, values={})
            activate(tools, [selection], platform)
            target = tools / "camera-v1.wasm"
            assert target.read_bytes() == camera_program()
            activate(tools, [], platform)
            assert not target.exists()
