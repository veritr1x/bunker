"""Tests for language_packs.py: building and shipping language packs."""

import contextlib
import io
import json
import re

import pytest
from language_packs import build_pack, main, write_shipped


class TestLanguagePacks:
    @pytest.fixture(autouse=True)
    def pack_dirs(self, tmp_path):
        self.tmp = tmp_path
        self.translations = tmp_path / "translations"
        self.out = tmp_path / "out"

    def put(self, rel, data):
        path = self.translations / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def test_pack_merges_areas_and_master(self):
        self.put("game/ui/pt-BR.json", {"a": "x"})
        self.put("game/skill/pt-BR.json", {"b": "y", "c": ""})
        self.put("game/ui/en.json", {"a": "A"})
        self.put("master/pt-BR.json", {"m_gift_text.1": "z"})
        pack = build_pack(self.translations, "pt-BR", "Português")
        assert pack["format"] == 1
        assert pack["language"] == "pt-BR"
        assert pack["name"] == "Português"
        assert pack["game"] == {"a": "x", "b": "y"}
        assert pack["master"] == {"m_gift_text.1": "z"}

    def test_pack_has_bunker_texts(self):
        self.put("bunker/pt-BR.json", {"common.close": "Fechar", "common.save": ""})
        pack = build_pack(self.translations, "pt-BR", "P")
        assert pack["bunker"] == {"common.close": "Fechar"}
        first = pack["version"]
        self.put("bunker/pt-BR.json", {"common.close": "Fecha"})
        assert first != build_pack(self.translations, "pt-BR", "P")["version"]

    def test_version_follows_the_content(self):
        self.put("game/ui/pt-BR.json", {"a": "x"})
        first = build_pack(self.translations, "pt-BR", "P")["version"]
        assert first == build_pack(self.translations, "pt-BR", "P")["version"]
        assert re.search(r"^[0-9a-f]{12}$", first)
        self.put("game/ui/pt-BR.json", {"a": "y"})
        assert first != build_pack(self.translations, "pt-BR", "P")["version"]

    def test_only_shipped_languages_are_written(self):
        self.put("languages.json", {"pt-BR": {"name": "Português", "ship": True}, "pl": {"name": "Polski", "ship": False}})
        self.put("game/ui/pt-BR.json", {"a": "x"})
        self.put("game/ui/pl.json", {"a": "y"})
        self.out.mkdir()
        (self.out / "fr.json").write_text("{}")
        written = write_shipped(self.translations, self.out)
        assert [p.name for p in written] == ["pt-BR.json"]
        assert sorted(p.name for p in self.out.iterdir()) == ["pt-BR.json"]
        pack = json.loads((self.out / "pt-BR.json").read_text(encoding="utf-8"))
        assert (pack["language"], pack["game"]) == ("pt-BR", {"a": "x"})

    def test_game_languages_are_never_shipped(self):
        self.put("languages.json", {"ja": {"name": "日本語", "ship": True}, "en": {"name": "English", "ship": True}})
        self.put("game/ui/ja.json", {"a": "エー"})
        assert write_shipped(self.translations, self.out) == []

    def test_a_code_the_device_would_refuse_fails_the_build(self):
        self.put("languages.json", {"pt_BR": {"name": "Português", "ship": True}})
        with pytest.raises(ValueError, match="pt_BR"):
            write_shipped(self.translations, self.out)

    def test_command_builds_one_pack_to_try(self):
        self.put("languages.json", {"pl": {"name": "Polski", "ship": False}})
        self.put("game/ui/pl.json", {"a": "x"})
        out = self.tmp / "pl-pack.json"
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            assert main(["pl", "--translations", str(self.translations), "--out", str(out)]) == 0
        assert "1 game texts" in printed.getvalue()
        pack = json.loads(out.read_text(encoding="utf-8"))
        assert (pack["language"], pack["name"], pack["game"]) == ("pl", "Polski", {"a": "x"})

    def test_command_refuses_an_unknown_language(self):
        self.put("languages.json", {})
        with pytest.raises(SystemExit, match=r"languages\.json"):
            main(["pl", "--translations", str(self.translations), "--out", str(self.tmp / "x.json")])

    def test_command_explains_bad_input(self):
        out = str(self.tmp / "x.json")
        with pytest.raises(SystemExit, match=r"languages\.json"):  # missing
            main(["pl", "--translations", str(self.translations), "--out", out])
        self.put("languages.json", {"pl": "Polski"})
        with pytest.raises(SystemExit, match="pl"):
            main(["pl", "--translations", str(self.translations), "--out", out])
        self.put("languages.json", {"pl_PL": {"name": "Polski", "ship": False}})
        with pytest.raises(SystemExit, match="language code"):
            main(["pl_PL", "--translations", str(self.translations), "--out", out])

    def test_no_languages(self):
        self.put("languages.json", {})
        assert write_shipped(self.translations, self.out) == []
