"""Tests for export_translations.py: building and writing translation catalogues."""

import json

from export_translations import game_catalogue, write_catalogue
from game_text import Text

EMPTY_MASTER: dict[str, dict[str, str]] = {"en": {}, "ja": {}, "ko": {}}


class TestGameCatalogue:
    def test_catalogue_by_area_with_context(self):
        en = {"ui.a": Text("A", "ui"), "skill.b": Text("B", "skill/skill_0000010")}
        ja = {"ui.a": Text("エー", "ui"), "only.ja": Text("x", "ui")}
        cat = game_catalogue(en, {"ja": ja, "ko": {}})
        assert cat["ui"]["en"] == {"ui.a": "A"}
        assert cat["ui"]["ja"] == {"ui.a": "エー"}
        assert cat["skill"]["en"] == {"skill.b": "B"}
        assert cat["skill"]["ja"] == {}
        assert "only.ja" not in cat["ui"]["ja"]
        assert cat["ui"]["ko"] == {}

    def test_context_follows_the_english_area(self):
        # the Japanese text sits in another bundle, but the key belongs to its English area
        cat = game_catalogue({"k": Text("K", "skill")}, {"ja": {"k": Text("ケー", "ui")}, "ko": {}})
        assert cat["skill"]["ja"] == {"k": "ケー"}
        assert "ui" not in cat


class TestWriteCatalogue:
    def test_files_and_format(self, tmp_path):
        game = {"ui": {"en": {"b": "ō…", "a": "x"}, "ja": {}, "ko": {}}}
        written = write_catalogue(tmp_path, game, {"en": {"m_gift_text.1": "G"}, "ja": {}, "ko": {}})
        text = (tmp_path / "game/ui/en.json").read_text(encoding="utf-8")
        assert text == '{\n  "a": "x",\n  "b": "ō…"\n}\n'
        assert json.loads((tmp_path / "master/en.json").read_text(encoding="utf-8")) == {"m_gift_text.1": "G"}
        assert sorted(p.relative_to(tmp_path).as_posix() for p in written) == [
            "game/ui/en.json",
            "game/ui/ja.json",
            "game/ui/ko.json",
            "master/en.json",
            "master/ja.json",
            "master/ko.json",
        ]

    def test_rerun_is_byte_identical(self, tmp_path):
        # The same texts in another order write the same bytes (sorted keys), so a re-export makes no diff.
        game = {"ui": {"en": {"z": "1", "a": "日本"}, "ja": {"a": "日本"}, "ko": {}}}
        reordered = {"ui": {"ko": {}, "ja": {"a": "日本"}, "en": {"a": "日本", "z": "1"}}}
        first = {p: p.read_bytes() for p in write_catalogue(tmp_path, game, EMPTY_MASTER)}
        second = {p: p.read_bytes() for p in write_catalogue(tmp_path, reordered, EMPTY_MASTER)}
        assert first == second

    def test_templates_of_a_dropped_area_are_removed(self, tmp_path):
        write_catalogue(
            tmp_path, {"ui": {"en": {"a": "one"}, "ja": {}, "ko": {}}, "old": {"en": {"b": "two"}, "ja": {}, "ko": {}}}, EMPTY_MASTER
        )
        theirs = tmp_path / "game/old/pt-BR.json"
        theirs.write_bytes(b'{"b": "dois"}')
        write_catalogue(tmp_path, {"ui": {"en": {"a": "one"}, "ja": {}, "ko": {}}}, EMPTY_MASTER)
        for lang in ("en", "ja", "ko"):
            assert not (tmp_path / f"game/old/{lang}.json").exists(), lang
            assert (tmp_path / f"game/ui/{lang}.json").exists(), lang
        # A translation of the dropped area stays, so the check names it (no en.json to translate).
        assert theirs.read_bytes() == b'{"b": "dois"}'

    def test_leaves_translator_files_alone(self, tmp_path):
        theirs = tmp_path / "game/ui/pt-BR.json"
        theirs.parent.mkdir(parents=True)
        theirs.write_bytes(b'{"a": "um"}')
        write_catalogue(tmp_path, {"ui": {"en": {"a": "one"}, "ja": {}, "ko": {}}}, EMPTY_MASTER)
        assert theirs.read_bytes() == b'{"a": "um"}'

    def test_escaped_newline_kept(self, tmp_path):
        write_catalogue(tmp_path, {"ui": {"en": {"a": "a\\nb"}, "ja": {}, "ko": {}}}, EMPTY_MASTER)
        raw = (tmp_path / "game/ui/en.json").read_text(encoding="utf-8")
        assert '"a\\\\nb"' in raw
        assert json.loads(raw)["a"] == "a\\nb"
