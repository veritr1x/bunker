"""Portable publishing and camera-v1 fixtures, after scripts/prepare.py."""
import io
import json
from pathlib import Path
import struct
import tempfile
import unittest
from zipfile import ZipFile

import shared_mods


def camera_program(fov=63):
    # memory 1..16 pages, field(n) = n * 32. The command starts at offset 64.
    command = struct.pack("<II5f", 1, 0, 2, -2, 0, 0, fov)
    return bytes.fromhex("0061736d01000000 01060160017f017f 03020100 050401010110 "
                         "071202066d656d6f72790200056669656c640000 0a09010700200041206c0b "
                         "0b23010041c0000b1c") + command


class SharedMods(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def pack(self, program=None, **fields):
        path = self.root / "mod.zip"
        spec = dict(api=1, name="Test", id="test", author="Tests", version="1", **fields)
        with ZipFile(path, "w") as archive:
            if program is not None:
                spec["cameraProgram"] = "camera.wasm"
                archive.writestr("camera.wasm", program)
            archive.writestr("mod.json", json.dumps(spec))
        return path

    def test_camera_and_settings(self):
        code = camera_program()
        path = self.pack(code, camera=dict(distance=400), effects=dict(realTimeBattles=True))
        records, catalog, targets = shared_mods.resolve([path], {}, self.root)
        self.assertEqual(len(catalog), 1)
        self.assertEqual(set(targets), {"android", "ios", "windows", "linux"})
        self.assertTrue(records[0]["effects"]["realTimeBattles"])
        for blobs in targets.values():
            digest = blobs["camera-v1.wasm"]
            self.assertEqual((self.root / "blobs" / digest).read_bytes(), code)

    def test_game_program_published_once_and_conflicts_rejected(self):
        paths = []
        for id_ in ("first", "second"):
            path = self.root / (id_ + ".zip")
            paths.append(path)
            spec = dict(api=1, name=id_, id=id_, author="Tests", version="1",
                        gameProgram=dict(file="game.wasm"))
            with ZipFile(path, "w") as archive:
                archive.writestr("game.wasm", camera_program())
                archive.writestr("mod.json", json.dumps(spec))
        _, _, targets = shared_mods.resolve(paths[:1], {}, self.root)
        self.assertEqual(set(targets), {"android", "ios", "windows", "linux"})
        for blobs in targets.values():
            self.assertEqual(set(blobs), {"game-v1.bin"})
            blob = self.root / "blobs" / blobs["game-v1.bin"]
            self.assertEqual(blob.read_bytes(), b"RGH1" + bytes(72) + camera_program())
        (self.root / "collision").mkdir()
        with self.assertRaisesRegex(ValueError, "both control"):
            shared_mods.resolve(paths, {}, self.root / "collision")

    def test_invalid_program(self):
        with self.assertRaises(ValueError):
            shared_mods.resolve([self.pack(b"native", camera=dict(distance=400))], {}, self.root)

    def test_reject_platform_specific_tables(self):
        path = self.pack(effects=dict(realTimeBattles=True), patches=[
            dict(table="m_test", platforms=["android"], match=dict(Id=1), set=dict(Value=2))])
        with self.assertRaisesRegex(ValueError, "differ"):
            shared_mods.resolve([path], {}, self.root)

    def test_local_program_removed_on_disable(self):
        from external_mods import activate, install_pack, scan
        from external_mods.pages import Selection
        from unittest.mock import patch
        from types import SimpleNamespace
        import sys

        path = self.pack(camera_program(), camera=dict(distance=380))
        for platform in ("android", "ios", "linux", "windows"):
            with self.subTest(platform=platform):
                tools = self.root / platform / "tools"
                tools.mkdir(parents=True)
                config = SimpleNamespace(GAME_DB_PATH=tools / "game.db", DATA_DIR=tools)
                runtime = SimpleNamespace(write_json=lambda p, data: p.write_text(json.dumps(data)))
                with patch.dict(sys.modules, web=SimpleNamespace(config=config), android_runtime=runtime):
                    install_pack(tools, io.BytesIO(path.read_bytes()), platform)
                    mod, digest, _ = scan(tools, platform)[0]["test"]
                    selection = Selection(id=mod.id, enabled=True, digest=digest, values={})
                    activate(tools, [selection], platform)
                    target = tools / "camera-v1.wasm"
                    self.assertEqual(target.read_bytes(), camera_program())
                    activate(tools, [], platform)
                    self.assertFalse(target.exists())
