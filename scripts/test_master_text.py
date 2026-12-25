"""Tests for master_text.py: reading translated texts from master tables."""

import os
from pathlib import Path

import archive.index
import dump_masterdata
import master_text
import msgpack
import pytest
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
from master_text import MASTER_TEXT_TABLES, load_master_tables, texts_from_tables

ROOT = Path(__file__).resolve().parents[1]
MASTER = Path(os.environ.get("BUNKER_MASTER", ROOT / "inputs/20240404193219.bin.e"))


class TestTextsFromTables:
    def test_texts_by_language(self):
        tables = {
            "m_gift_text": [
                {"GiftTextId": 1, "LanguageType": 2, "Text": "Earned"},
                {"GiftTextId": 1, "LanguageType": 1, "Text": "獲得"},
                {"GiftTextId": 1, "LanguageType": 3, "Text": "획득"},
                {"GiftTextId": 2, "LanguageType": 9, "Text": "x"},
            ]
        }
        out = texts_from_tables(tables)
        assert out["en"] == {"m_gift_text.1": "Earned"}
        assert out["ja"] == {"m_gift_text.1": "獲得"}
        assert out["ko"] == {"m_gift_text.1": "획득"}

    def test_other_text_column(self):
        rows = {
            "m_webview_panel_mission_complete_flavor_text": [
                {"WebviewPanelMissionCompleteFlavorTextId": 7, "LanguageType": 2, "CompleteFlavorText": "Done"},
            ]
        }
        assert texts_from_tables(rows)["en"] == {"m_webview_panel_mission_complete_flavor_text.7": "Done"}

    def test_context_languages_keep_only_english_keys(self):
        tables = {
            "m_dokan_text": [
                {"DokanTextId": 1, "LanguageType": 2, "Text": "Hi"},
                {"DokanTextId": 1, "LanguageType": 1, "Text": "やあ"},
                {"DokanTextId": 5, "LanguageType": 1, "Text": "日本だけ"},
                {"DokanTextId": 6, "LanguageType": 3, "Text": "한국만"},
            ]
        }
        out = texts_from_tables(tables)
        assert out["ja"] == {"m_dokan_text.1": "やあ"}
        assert out["ko"] == {}

    def test_missing_tables_are_fine(self):
        assert texts_from_tables({}) == {"en": {}, "ja": {}, "ko": {}}


def encrypted_master(path: Path, toc: dict) -> Path:
    """A master data file (.bin.e) holding only a table of contents."""
    key, iv = bytes.fromhex(dump_masterdata.DEFAULT_KEY), bytes.fromhex(dump_masterdata.DEFAULT_IV)
    path.write_bytes(AES.new(key, AES.MODE_CBC, iv).encrypt(pad(msgpack.packb(toc), AES.block_size)))
    return path


class TestLoadTables:
    @pytest.fixture(autouse=True)
    def master_dir(self, tmp_path):
        self.dir = tmp_path

    def test_missing_table_is_an_error(self):
        master = encrypted_master(self.dir / "m.bin.e", {})
        with pytest.raises(ValueError, match="m_gift_text") as caught:
            load_master_tables(master, ["m_gift_text"])
        assert "m_gift_text" in str(caught.value)

    def test_archive_shares_the_loader(self):
        # Pod Programs' Archive reads the same file; one loader serves both. It tolerates missing tables.
        master = encrypted_master(self.dir / "m.bin.e", {})
        assert archive.index.load_tables(master, ["m_gift_text"]) == {}
        assert master_text.load_tables is archive.index.load_tables


@pytest.mark.skipif(not MASTER.is_file(), reason="Requires the master data (set BUNKER_MASTER to the .bin.e file).")
class TestRealMaster:
    def test_every_table_has_english(self):
        en = texts_from_tables(load_master_tables(MASTER, MASTER_TEXT_TABLES))["en"]
        for table in MASTER_TEXT_TABLES:
            assert any(key.startswith(table + ".") for key in en), table
