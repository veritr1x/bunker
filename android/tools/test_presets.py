#!/usr/bin/env python3
"""Pod Programs › Content presets (android_patcher.arguments): which event
chapters a preset keeps. Needs the uv environment."""

import hashlib
import json
from pathlib import Path

import android_calendar
import android_patcher as ap
import pytest
from patcher import patch_masterdata

from web import config

ROOT = Path(__file__).resolve().parents[2]

CONFIG = json.loads((ROOT / "android/app/src/main/python/patcher/config.json").read_text())
# EventQuestType: 1 marathon (limited), 6 character, 7 Dark Memories, 8 cage,
# 10 Abyss Tower, 11 Recollections of Dusk, 12 Labyrinth.
CHAPTERS = [
    {"EventQuestChapterId": 572, "EventQuestType": 1},
    {"EventQuestChapterId": 901, "EventQuestType": 6},
    {"EventQuestChapterId": 99001, "EventQuestType": 7},
    {"EventQuestChapterId": 300001, "EventQuestType": 8},
    {"EventQuestChapterId": 701, "EventQuestType": 10},
    {"EventQuestChapterId": 500001, "EventQuestType": 11},
    {"EventQuestChapterId": 900001, "EventQuestType": 12},
]


# A summon medal (8170) sold for at the exchange shop 8170, and a shop that
# takes something else (5999, gold).
MEDAL_TABLES = {
    "GachaMedal": [{"GachaMedalId": 8170, "ConsumableItemId": 8170, "ShopTransitionGachaId": 617}],
    "ShopItem": [{"ShopItemId": 817001, "PriceType": 1, "PriceId": 8170}, {"ShopItemId": 500101, "PriceType": 1, "PriceId": 1}],
    "ShopItemCell": [{"ShopItemCellId": 817001, "ShopItemId": 817001}, {"ShopItemCellId": 500101, "ShopItemId": 500101}],
    "ShopItemCellGroup": [
        {"ShopItemCellGroupId": 817001, "ShopItemCellId": 817001},
        {"ShopItemCellGroupId": 500101, "ShopItemCellId": 500101},
    ],
    "Shop": [{"ShopId": 8170, "ShopItemCellGroupId": 817001}, {"ShopId": 5999, "ShopItemCellGroupId": 500101}],
}


def shops(arguments):
    return {s.strip() for s in arguments[arguments.index("--exchange-shops") + 1].split(",")}


def kept(arguments):
    ids = set()
    for part in arguments[arguments.index("--event-quests") + 1].split(","):
        part = part.strip()
        if "-" in part:
            low, high = part.split("-")
            ids |= set(range(int(low), int(high) + 1))
        elif part:
            ids.add(int(part))
    return ids


class TestPresets:
    @pytest.fixture(autouse=True)
    def _preset_tables(self, tmp_path, monkeypatch):
        self.dir = tmp_path
        (self.dir / "EntityMEventQuestChapterTable.json").write_text(json.dumps(CHAPTERS))
        monkeypatch.setattr(config, "MASTERDATA_DIR", self.dir, raising=False)
        yield

    def test_every_preset_keeps_the_permanent_chapters(self):
        # A preset left them out: Dark Memories and Recollections of Dusk were empty.
        for preset, _ in ap.PRESETS + ap.SPLITS:
            assert {901, 99001, 300001, 701, 500001, 900001} <= kept(ap.arguments(preset, CONFIG)), preset

    def test_variation_presets_use_the_same_ticket_builder_as_content_choices(self, monkeypatch):
        for preset in ("Var", "Var_1", "Var_2", "Var_3", "Var_4"):
            calls = []
            with monkeypatch.context() as patch_build:
                patch_build.setattr(ap, "_build", lambda *args, calls=calls, **kwargs: calls.append((args, kwargs)))
                ap.apply_preset(preset, CONFIG)
            assert calls == [((ap.arguments(preset, CONFIG), preset), {})]

    def test_the_main_events_match_the_standalone_builder(self):
        # The patcher numbers chapters by their place in the list. A different start gives
        # other game data than the builder's, and a new install is no longer recognised.
        main = ap.expand(CONFIG, "EVENTS_MAIN").replace(" ", "") + ","
        for defaults in patch_masterdata.BUILDER_DEFAULTS.values():
            assert defaults["event_quests"].startswith(main + "501,")

    def test_limited_events_follow_the_preset(self):
        assert 572 not in kept(ap.arguments("Clear", CONFIG))

    def test_the_preset_selection_is_kept(self):
        assert 501 in kept(ap.arguments("Rec_1", CONFIG))
        assert 501 not in kept(ap.arguments("Clear", CONFIG))

    def test_the_gacha_presets_open_every_summon_medal_exchange(self):
        # The configuration lists the exchanges of its own summons only; with
        # the calendar off every summon is open, the weekly ones among them.
        for name, rows in MEDAL_TABLES.items():
            (self.dir / f"EntityM{name}Table.json").write_text(json.dumps(rows))
        for preset in ("Full", "Gacha"):
            assert "8170" in shops(ap.arguments(preset, CONFIG)), preset
        # One part of the summons opens its own exchanges only: 8170's summon (617) is not a home banner's.
        for preset in ("Clear", "Rec", "Var_1", "Gacha_1"):
            assert "8170" not in shops(ap.arguments(preset, CONFIG)), preset
        assert "5999" not in shops(ap.arguments("Full", CONFIG))  # sells for gold

    def test_without_game_tables_the_preset_is_as_configured(self):
        (self.dir / "EntityMEventQuestChapterTable.json").unlink()
        assert kept(ap.arguments("Clear", CONFIG)) == kept(["--event-quests", ap.expand(CONFIG, "EVENTS_MAIN")])


APPLY_PRESET = ap.apply_preset  # Update's tests replace it


class TestUpdate:
    """After an update the preset's master data is built again (android_patcher.reapply_preset)."""

    @pytest.fixture(autouse=True)
    def _update_env(self, tmp_path, monkeypatch):
        self.dir = tmp_path
        (self.dir / "saves").mkdir()
        self.master = self.dir / "master.bin.e"
        self.master.write_bytes(b"made by Story")
        self.applied = []
        monkeypatch.setattr(config, "DATA_DIR", self.dir / "tools", raising=False)
        monkeypatch.setattr(config, "GAME_DB_PATH", self.dir / "saves/game.db", raising=False)
        monkeypatch.setattr(config, "find_master_data_bin", lambda: self.master, raising=False)
        monkeypatch.setattr(ap, "apply_preset", lambda preset, cfg: self.applied.append(preset))
        monkeypatch.setattr(ap, "get_config", lambda: CONFIG)
        (self.dir / "tools").mkdir()
        yield

    def made_by(self, label, data=b"made by Story"):
        ap.runtime.write_json(
            ap.folder() / "active.json",
            {
                "label": label,
                "sha256": ap.runtime.fingerprint(self.master) if data is None else hashlib.sha256(data).hexdigest(),
            },
        )

    def test_a_preset_is_applied_again_with_the_new_build(self):
        self.made_by("Story")
        assert ap.update_for("1.6.3")
        assert self.applied == ["Clear"]
        assert ap.updated_file().read_text() == "1.6.3"

    def test_once_per_version(self):
        self.made_by("Record 2")
        ap.update_for("1.6.3")
        assert not ap.update_for("1.6.3")
        assert self.applied == ["Rec_2"]

    def test_master_data_changed_since_is_left_alone(self):
        # Imported or restored after the preset: active.json no longer matches.
        self.made_by("Story", data=b"something else")
        ap.update_for("1.6.3")
        assert self.applied == []

    def test_restored_snapshot_is_left_alone(self):
        self.made_by("Restored snapshot", data=None)
        ap.update_for("1.6.3")
        assert self.applied == []

    def test_no_preset_is_left_alone(self):
        assert ap.update_for("1.6.3")
        assert self.applied == []

    def test_a_preset_is_stored_by_its_key(self, monkeypatch):
        # active.json keeps the preset's key, not its English name: rewording the name keeps it found.
        origin = ap.folder() / "origin.bin.e"
        origin.write_bytes(b"original")
        activated = []
        with monkeypatch.context() as patch_apply:
            patch_apply.setattr(ap.runtime, "cli", lambda module, args: "")
            expanded = []
            patch_apply.setattr("android_calendar.expand_open_runs", expanded.append)
            patch_apply.setattr(ap, "activate", lambda candidate, label, choices=None: activated.append(label))
            APPLY_PRESET("Rec_2", CONFIG)
        assert expanded == [ap.folder() / "candidate.bin.e"]
        assert activated == ["Rec_2"]
        self.made_by("Rec_2")
        ap.update_for("1.6.3")
        assert self.applied == ["Rec_2"]

    def test_an_old_english_label_is_read_once_as_its_key(self):
        # Files written before keys were stored: the English name still finds its preset, and becomes the key.
        self.made_by("Record 2")
        ap.update_for("1.6.3")
        assert self.applied == ["Rec_2"]
        assert ap.runtime.read_json(ap.folder() / "active.json")["label"] == "Rec_2"

    def test_labels_are_shown_in_words(self):
        for stored, shown in (
            ("Gacha_3", "Gacha 3"),
            ("Gacha 3", "Gacha 3"),
            ("Full", "All content"),
            ("All content", "All content"),
            ("restored", "Restored snapshot"),
            ("Restored snapshot", "Restored snapshot"),
            ("calendar-4", "Original calendar · loop 4"),
            ("Original calendar · loop 4", "Original calendar · loop 4"),
            ("Something else", "Something else"),
        ):
            assert ap.shown_label(stored) == shown, stored

    def test_with_the_calendar_on_the_preset_is_not_applied(self, monkeypatch):
        self.made_by("Story")
        with monkeypatch.context() as patch_calendar:
            patch_calendar.setattr(android_calendar, "read_state", lambda: {"loop": 1})
            ap.update_for("1.6.3")
        assert self.applied == []
