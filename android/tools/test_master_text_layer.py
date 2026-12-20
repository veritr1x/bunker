#!/usr/bin/env python3
"""A language pack's master section in the game data (android_master_text): the English rows (LanguageType 2) of
the five text tables take the pack's words; Japanese and Korean rows and everything else stay. Uses the real master
data; skipped without it."""

import json
from pathlib import Path
from types import SimpleNamespace

import android_calendar as cal
import android_challenges as ch
import android_master_text as mt
import master_text
import pytest
from patcher import patch_masterdata as pm

ROOT = Path(__file__).resolve().parents[2]

ORIGINAL = ROOT / "inputs/20240404193219.bin.e"


@pytest.fixture(scope="module")
def master_data():
    if not ORIGINAL.is_file():
        pytest.skip("needs inputs/20240404193219.bin.e")
    toc, blob = cal.read_master(ORIGINAL)
    return SimpleNamespace(toc=toc, blob=blob)


class TestTexts:
    def test_the_tables_are_the_exports(self):
        assert mt.TABLES == master_text.MASTER_TEXT_TABLES

    def test_only_strings_of_the_five_tables(self):
        pack = {
            "master": {
                "m_dokan_text.100": "Hallo",
                "m_gift_text.1": 7,
                "m_quest.1": "x",
                "m_dokan_text": "y",
                "m_dokan_text.abc": "z",
                "m_navi_cut_in_text.5": "",
            },
            "bunker": {"pods.gift.sender_in_game": "Von Bunker, mit Liebe."},
        }
        assert mt.texts(pack) == {"m_dokan_text.100": "Hallo", "m_gift_text.90000": "Von Bunker, mit Liebe."}
        assert mt.texts({}) == {}
        assert mt.texts({"master": ["m_dokan_text.100"], "bunker": "x"}) == {}

    def test_the_bunker_gift_text_is_the_catalogues(self):
        # what the patcher adds in every language is the English the catalogue gives translators
        english = json.loads((ROOT / "translations/bunker/en.json").read_text())[mt.BUNKER_GIFT_KEY]
        assert {row[2] for row in pm.TABLE_ROW_ADDITIONS["m_gift_text"]} == {english}
        assert {row[0] for row in pm.TABLE_ROW_ADDITIONS["m_gift_text"]} == {int(mt.BUNKER_GIFT.rpartition(".")[2])}

    def test_hostile_keys_and_values_are_left_out(self):
        # isdigit() takes "²" and 5,000 digits, which int() refuses; a lone surrogate cannot be written to the data
        pack = {
            "master": {
                "m_dokan_text.²": "x",
                "m_dokan_text." + "9" * 5000: "x",
                "m_dokan_text.-5": "x",
                "m_dokan_text.100": "a\ud800b",
                "m_dokan_text.101": "fine",
            }
        }
        assert mt.texts(pack) == {"m_dokan_text.101": "fine"}

    def test_fingerprint(self):
        assert mt.fingerprint({}) == ""
        assert mt.fingerprint({"a": "1", "b": "2"}) == mt.fingerprint({"b": "2", "a": "1"})
        assert mt.fingerprint({"a": "1"}) != mt.fingerprint({"a": "2"})


class TestApply:
    def rows(self, master_data, table, changed=None):
        return ch.records(master_data.toc, master_data.blob, changed or {}, table)

    def test_english_rows_take_the_pack(self, master_data):
        changed = {}
        n = mt.apply(
            master_data.toc,
            master_data.blob,
            changed,
            {"m_dokan_text.100": "⟦Dimos⟧", "m_webview_panel_mission_complete_flavor_text.101": "⟦flavour⟧"},
        )
        assert n == 2
        dokan = {(r["DokanTextId"], r["LanguageType"]): r["Text"] for r in self.rows(master_data, "m_dokan_text", changed)}
        before = {(r["DokanTextId"], r["LanguageType"]): r["Text"] for r in self.rows(master_data, "m_dokan_text")}
        assert dokan[(100, 2)] == "⟦Dimos⟧"
        assert dokan[(100, 1)] == before[(100, 1)]  # Japanese stays
        assert dokan[(100, 3)] == before[(100, 3)]  # Korean stays
        assert {k: v for k, v in dokan.items() if k != (100, 2)} == {k: v for k, v in before.items() if k != (100, 2)}
        flavour = {
            r["WebviewPanelMissionCompleteFlavorTextId"]: r["CompleteFlavorText"]
            for r in self.rows(master_data, "m_webview_panel_mission_complete_flavor_text", changed)
            if r["LanguageType"] == 2
        }
        assert flavour[101] == "⟦flavour⟧"

    def test_ids_the_data_lacks_change_nothing(self, master_data):
        changed = {}
        assert mt.apply(master_data.toc, master_data.blob, changed, {"m_dokan_text.99999999": "x"}) == 0
        assert mt.apply(master_data.toc, master_data.blob, changed, {}) == 0
        assert changed == {}

    def test_the_bunker_gift_text_follows_the_pack(self, master_data):
        # The patcher adds Bunker's gift row (90000) in every language; the pack's word goes to the English row.
        changed = {}
        pm.apply_to_table(
            master_data.toc, master_data.blob, changed, "m_gift_text", lambda b: pm.add_table_rows(b, pm.TABLE_ROW_ADDITIONS["m_gift_text"])
        )
        assert mt.apply(master_data.toc, master_data.blob, changed, {"m_gift_text.90000": "Von Bunker, mit Liebe."}) == 1
        gift = {(r["GiftTextId"], r["LanguageType"]): r["Text"] for r in self.rows(master_data, "m_gift_text", changed)}
        assert gift[(90000, 2)] == "Von Bunker, mit Liebe."
        assert gift[(90000, 1)] == "From Bunker, with love."
