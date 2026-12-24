#!/usr/bin/env python3
"""Mods › Challenges in every game data the game loads: activate (presets,
calendar loops, restores, the gift text), the calendar's next-loop and
original-dates files, and a change on the Mods page. A challenge is applied
once, never twice, and turning them off gives back the game data exactly.
Uses the real master data; skipped without it."""

import shutil
import tempfile
from pathlib import Path
from types import SimpleNamespace

import android_calendar as cal
import android_challenges as ch
import android_gift
import android_mods
import android_patcher as patcher
import android_runtime
import pytest

from web import config

ROOT = Path(__file__).resolve().parents[2]
ORIGINAL = ROOT / "inputs/20240404193219.bin.e"


@pytest.fixture(scope="class")
def live_master():
    if not ORIGINAL.is_file():
        pytest.skip("needs inputs/20240404193219.bin.e")
    toc, blob = cal.read_master(ORIGINAL)
    linear = ch.linear_enemy_costumes(toc, blob, {})
    exempt = ch.unscaled_enemy_costumes(toc, blob, {})
    rows = ch.records(toc, blob, {}, "m_battle_npc_costume")
    probe = next(
        i
        for i, r in enumerate(rows)
        if r["CostumeId"] in linear and r["Level"] > 0 and (r["BattleNpcId"], r["BattleNpcCostumeUuid"]) not in exempt
    )
    return SimpleNamespace(probe=probe, level=rows[probe]["Level"])


class TestLive:
    @pytest.fixture(autouse=True)
    def live_environment(self, monkeypatch):
        self._tmp = tempfile.TemporaryDirectory()
        try:
            self.dir = Path(self._tmp.name)
            self.master = self.dir / "release" / "20240404193219.bin.e"
            self.master.parent.mkdir()
            shutil.copyfile(ORIGINAL, self.master)
            (self.dir / "data").mkdir()
            (self.dir / "save").mkdir()
            for obj, name, value in (
                (config, "DATA_DIR", self.dir / "data"),
                (config, "GAME_DB_PATH", self.dir / "save" / "game.db"),
                (config, "RELEASE_DIR", self.master.parent),
                (config, "find_master_data_bin", lambda: self.master),
                (android_runtime, "prepare_data", lambda: None),
                (patcher, "validate_master", lambda path: None),
            ):
                monkeypatch.setattr(obj, name, value, raising=False)
            yield
        finally:
            self._tmp.cleanup()

    def mods(self, **kw):
        android_mods.write_settings(kw)

    def live_level(self, master, path=None):
        toc, blob = cal.read_master(path or self.master)
        return ch.records(toc, blob, {}, "m_battle_npc_costume")[master.probe]["Level"]

    def activate_copy_of(self, source, label="Test"):
        candidate = patcher.folder() / "candidate.bin.e"
        shutil.copyfile(source, candidate)
        patcher.activate(candidate, label)

    def test_activate_applies_challenges(self, live_master):
        self.mods(hardEnemies=2)
        self.activate_copy_of(ORIGINAL)
        assert self.live_level(live_master) == live_master.level * 2
        assert ch.unchallenged_master().read_bytes() == ORIGINAL.read_bytes()

    def test_restore_and_gift_never_double_challenge(self, live_master):
        self.mods(hardEnemies=2)
        self.activate_copy_of(ORIGINAL)
        self.activate_copy_of(self.master, "Imported master data")  # the live (challenged) file handed back
        assert self.live_level(live_master) == live_master.level * 2
        android_gift._add_gift_text_to_game()
        assert self.live_level(live_master) == live_master.level * 2
        toc, blob = cal.read_master(self.master)  # has_gift_text reads the prepared catalog, stubbed here
        assert any(r["GiftTextId"] == android_gift.GIFT_TEXT_ID for r in ch.records(toc, blob, {}, "m_gift_text"))
        for snapshot in patcher.master_history():  # snapshots hold unchallenged game data
            assert self.live_level(live_master, snapshot) == live_master.level
        self.activate_copy_of(patcher.master_history()[-1], "Restored snapshot")
        assert self.live_level(live_master) == live_master.level * 2

    def test_off_restores_exactly(self, live_master):
        self.activate_copy_of(ORIGINAL)
        for settings in ({"hardEnemies": 2}, {"hardEnemies": 5}, {"hardEnemies": 5, "weaknessOnly": True}, {}):
            self.mods(**settings)
            ch.reapply()
        assert self.master.read_bytes() == ORIGINAL.read_bytes()
        assert not list(patcher.folder().glob("unchallenged-*"))

    def test_calendar_next_and_view_are_challenged(self, live_master):
        self.mods(hardEnemies=2)
        self.activate_copy_of(ORIGINAL)
        nxt = self.master.parent / cal.NEXT_NAME
        shutil.copyfile(ORIGINAL, nxt)
        ch.finish(nxt)
        assert self.live_level(live_master, nxt) == live_master.level * 2
        # The server rolls over to the next loop by itself: the copy is still known.
        shutil.copyfile(nxt, self.master)
        assert ch.unchallenged_master().read_bytes() == ORIGINAL.read_bytes()

    def test_calendar_files_arrive_challenged(self, live_master, monkeypatch):
        # The server may load the next loop or the original-dates copy at any
        # moment, so each must be challenged before it takes its place.
        self.mods(hardEnemies=2)
        self.activate_copy_of(ORIGINAL)
        placed, replace = [], cal.os.replace

        def watch(src, dst):
            replace(src, dst)
            if Path(dst) in (cal.next_file(), cal.view_file()):
                placed.append((Path(dst).name, self.live_level(live_master, dst)))

        with monkeypatch.context() as m:
            m.setattr(cal, "build_master", lambda origin, output, *a, **k: shutil.copyfile(ORIGINAL, output))
            m.setattr(cal, "origin_file", lambda: ORIGINAL)
            m.setattr(cal, "open_chapters", lambda state: None)
            m.setattr(cal.os, "replace", watch)
            cal.prepare_next({"loop": 1, "loopStart": cal.LAUNCH})
            cal.build_view({"loop": 1, "loopStart": cal.LAUNCH})
        assert sorted(placed) == sorted([(cal.next_file().name, live_master.level * 2), (cal.view_file().name, live_master.level * 2)])
        shutil.copyfile(cal.next_file(), self.master)  # the server rolls over by itself
        assert ch.unchallenged_master().read_bytes() == ORIGINAL.read_bytes()

    def test_mods_save_reapplies_only_on_challenge_change(self, live_master):
        self.activate_copy_of(ORIGINAL)
        before = self.master.read_bytes()
        assert not android_mods.save_settings({"staminaFree": True})
        assert self.master.read_bytes() == before
        assert android_mods.save_settings({"staminaFree": True, "slowSkills": True})
        assert self.master.read_bytes() != before
        assert not android_mods.save_settings({"staminaFree": False, "slowSkills": True})
        assert android_mods.save_settings({})
        assert self.master.read_bytes() == before

    def test_failed_reapply_keeps_the_settings_and_retries(self, live_master, monkeypatch):
        self.activate_copy_of(ORIGINAL)

        def fail_reapply(*args, **kwargs):
            raise RuntimeError("disk full")

        with monkeypatch.context() as m:
            m.setattr(ch, "reapply", fail_reapply)
            with pytest.raises(RuntimeError):
                android_mods.save_settings({"hardEnemies": 2})
        assert android_mods.read_settings()["hardEnemies"] == 1  # mods.json is as the game data
        assert self.live_level(live_master) == live_master.level
        # The same choice again is applied, not taken as already done.
        self.mods(hardEnemies=2)  # e.g. written by an older build, or a save that failed after writing
        assert android_mods.save_settings({"hardEnemies": 2})
        assert self.live_level(live_master) == live_master.level * 2

    def test_toggle_subjugation_rebuilds_once_from_the_clean_master(self, live_master):
        original = self.master.read_bytes()
        assert not android_mods.save_settings({"hardEnemiesSubjugation": True})
        assert self.master.read_bytes() == original
        assert android_mods.save_settings({"hardEnemies": 2})
        ordinary = self.master.read_bytes()
        enabled = {"hardEnemies": 2, "hardEnemiesSubjugation": True}
        assert android_mods.save_settings(enabled)
        assert ch.applied_challenges()["hardEnemiesSubjugation"]
        assert self.master.read_bytes() != ordinary
        assert not android_mods.save_settings(enabled)
        assert self.live_level(live_master) == live_master.level * 2
        assert android_mods.save_settings({"hardEnemies": 2})
        assert self.master.read_bytes() == ordinary
        assert android_mods.save_settings({})
        assert self.master.read_bytes() == original

    def test_rollback_keeps_the_challenges(self, live_master, monkeypatch):
        self.mods(hardEnemies=2)
        self.activate_copy_of(ORIGINAL)
        calls = []

        def prepare():
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("catalog failed")

        # An identical Apply skips catalogue preparation. Use a different
        # candidate so the failed rebuild must actually restore the master.
        previous = self.master.read_bytes()
        other = self.dir / "other.bin.e"
        assert ch.transform(ORIGINAL, other, {"weaknessOnly": True}, words={})
        with monkeypatch.context() as m:
            m.setattr(android_runtime, "prepare_data", prepare)
            with pytest.raises(RuntimeError, match="catalog failed"):
                self.activate_copy_of(other, "Preset")
        assert self.master.read_bytes() == previous
        assert self.live_level(live_master) == live_master.level * 2
