"""Pod Programs › Language: language packs on the device (no FastAPI needed)."""

import json
import tempfile
from pathlib import Path

import bunker_language
import pod_file_cache
import pytest
from bunker_language import ENGLISH_TEXTS, MAX_PACK_BYTES, Languages, PackError, PackInfo, read_pack

ROOT = Path(__file__).resolve().parents[2]


def pack(language="pt-BR", game=None, **extra):
    return json.dumps(
        {"format": 1, "language": language, "name": "Português", "version": "1", "game": {"a": "x"} if game is None else game, **extra},
        ensure_ascii=False,
    ).encode()


class TestReadPack:
    def test_reads_a_pack(self):
        info = read_pack(pack(game={"a": "x", "b": "", "c": "l\nl", "d": 7, "e": "r\rx"}))
        assert (info.language, info.name, info.version, info.texts) == ("pt-BR", "Português", "1", 1)

    @pytest.mark.parametrize(
        "data",
        [
            pytest.param(b"PK\x03\x04", id="not-a-zip"),
            pytest.param(b"{}", id="empty-object"),
            pytest.param(json.dumps({"format": 2, "language": "pt", "game": {}}).encode(), id="format-2"),
            pytest.param(json.dumps({"a": "x"}).encode(), id="missing-format"),
            pytest.param(json.dumps({"format": 1, "language": "pt", "game": [1]}).encode(), id="game-list"),
            pytest.param(b"\xff\xfe not text", id="not-utf8"),
        ],
    )
    def test_refuses_what_is_not_a_pack(self, data):
        with pytest.raises(PackError):
            read_pack(data)

    @pytest.mark.parametrize(
        "data",
        [
            pytest.param(b'{"format":1,"language":"pt","name":5,"game":{}}', id="name-not-string"),
            pytest.param(b'{"format":1,"language":"pt","version":1,"game":{}}', id="version-not-string"),
            pytest.param(b'{"format":1,"language":"pt","game":{"a":NaN}}', id="NaN-value"),
            pytest.param(b'{"format":1,"FORMAT":2,"language":"pt","game":{}}', id="case-insensitive-format"),
            pytest.param(b'{"format":1,"language":"pt","Game":{"a":"x"},"game":{}}', id="case-insensitive-game"),
            pytest.param(b"[" * 200000, id="deeply-nested"),
        ],
    )
    def test_refuses_what_the_server_refuses(self, data):
        # pack.go reads name and version as strings, refuses NaN, and matches keys ignoring case
        with pytest.raises(PackError):
            read_pack(data)

    def test_pack_bunker_section_optional(self):
        read_pack(b'{"format":1,"language":"pt","game":{}}')
        read_pack(b'{"format":1,"language":"pt","game":{},"bunker":{"common.close":"Fechar"}}')
        with pytest.raises(PackError):
            read_pack(b'{"format":1,"language":"pt","game":{},"bunker":["x"]}')

    def test_refuses_an_oversized_pack(self):
        with pytest.raises(PackError, match="too large"):
            read_pack(b" " * (MAX_PACK_BYTES + 1))

    @pytest.mark.parametrize(
        "language",
        [
            pytest.param("../../x", id="relative-path"),
            pytest.param("pt/../../y", id="nested-relative-path"),
            pytest.param("", id="empty"),
            pytest.param("p", id="too-short"),
            pytest.param("pt BR", id="space"),
            pytest.param("pt-BR/x", id="path-suffix"),
            pytest.param("pt\n", id="newline"),
        ],
    )
    def test_refuses_a_path_as_language(self, language):
        with pytest.raises(PackError):
            read_pack(pack(language=language))

    def test_percent(self):
        info = lambda n: PackInfo("loaded", "pt", "P", "1", n, Path("x"))
        assert [info(ENGLISH_TEXTS).percent, info(1436).percent, info(0).percent, info(ENGLISH_TEXTS * 2).percent] == [100, 1, 0, 100]


class TestLanguages:
    @pytest.fixture(autouse=True)
    def _language_files(self):
        self.dir = tempfile.TemporaryDirectory()
        try:
            base = Path(self.dir.name)
            self.translation, self.shipped = base / "translation", base / "shipped"
            self.languages = Languages(self.translation, self.shipped)
            self.active = self.translation / "active.json"
            yield
        finally:
            self.dir.cleanup()

    def test_load_choose_and_active(self):
        data = pack()
        info = self.languages.load(data)
        assert (info.source, info.language) == ("loaded", "pt-BR")
        assert self.languages.active() == "en"
        self.languages.choose("loaded:pt-BR")
        assert self.active.read_bytes() == data
        assert self.languages.active() == "loaded:pt-BR"
        self.languages.choose("en")
        assert not (self.active.exists())
        assert self.languages.active() == "en"

    def test_loading_again_replaces_the_pack(self):
        self.languages.load(pack(version="1"))
        self.languages.load(pack(game={"a": "x", "b": "y"}))
        assert [(p.language, p.texts) for p in self.languages.packs()] == [("pt-BR", 2)]

    def test_refused_file_stores_nothing(self):
        with pytest.raises(PackError):
            self.languages.load(b"PK\x03\x04")
        assert self.languages.packs() == []

    def test_shipped_pack_chosen(self):
        self.shipped.mkdir(parents=True)
        (self.shipped / "pl.json").write_bytes(pack(language="pl"))
        self.languages.load(pack())
        assert [(p.source, p.language) for p in self.languages.packs()] == [("shipped", "pl"), ("loaded", "pt-BR")]
        self.languages.choose("shipped:pl")
        assert self.languages.active() == "shipped:pl"

    def test_missing_shipped_folder(self):
        assert self.languages.packs() == []

    def test_removing_the_active_pack_goes_english(self):
        self.languages.load(pack())
        self.languages.choose("loaded:pt-BR")
        self.languages.remove("pt-BR")
        assert not ((self.translation / "packs/pt-BR.json").exists())
        assert not (self.active.exists())

    def test_removing_another_pack_keeps_the_choice(self):
        self.languages.load(pack())
        self.languages.load(pack(language="pl"))
        self.languages.choose("loaded:pt-BR")
        self.languages.remove("pl")
        assert self.languages.active() == "loaded:pt-BR"

    def test_unknown_active_pack(self):
        self.translation.mkdir(parents=True)
        self.active.write_bytes(pack(language="fr"))
        assert self.languages.active() == "other"
        self.languages.choose("en")
        assert self.languages.active() == "en"

    @pytest.mark.parametrize(
        "choice",
        [
            pytest.param("loaded:xx", id="unknown-loaded"),
            pytest.param("shipped:../a", id="shipped-path"),
            pytest.param("loaded:../../active", id="loaded-path"),
            pytest.param("fr", id="unknown-language"),
            pytest.param("", id="empty"),
        ],
    )
    def test_choose_refuses_unknown(self, choice):
        with pytest.raises(PackError):
            self.languages.choose(choice)
        assert not (self.active.exists())

    def test_remove_refuses_a_path(self):
        with pytest.raises(PackError):
            self.languages.remove("../active")

    def test_updated_shipped_pack_reaches_its_players(self):
        choice = Path(self.dir.name) / "tools" / "language.json"
        languages = Languages(self.translation, self.shipped, choice)
        self.shipped.mkdir(parents=True)
        (self.shipped / "pl.json").write_bytes(pack(language="pl"))
        languages.choose("shipped:pl")
        assert choice.is_file()
        newer = pack(language="pl", game={"a": "x", "b": "y"})
        (self.shipped / "pl.json").write_bytes(newer)  # a Bunker update ships a revised pack
        assert languages.refresh()
        assert self.active.read_bytes() == newer
        assert languages.active() == "shipped:pl"
        assert not (languages.refresh())  # already current

    def test_refresh_leaves_other_choices_alone(self):
        choice = Path(self.dir.name) / "tools" / "language.json"
        languages = Languages(self.translation, self.shipped, choice)
        languages.load(pack())
        languages.choose("loaded:pt-BR")
        assert not (choice.exists())
        assert not (languages.refresh())
        languages.choose("en")
        assert not (languages.refresh())
        assert not (self.active.exists())

    def test_shipped_language_dropped_keeps_its_last_copy(self):
        choice = Path(self.dir.name) / "tools" / "language.json"
        languages = Languages(self.translation, self.shipped, choice)
        self.shipped.mkdir(parents=True)
        (self.shipped / "pl.json").write_bytes(pack(language="pl"))
        languages.choose("shipped:pl")
        (self.shipped / "pl.json").unlink()
        assert not (languages.refresh())
        assert self.active.is_file()

    def test_status(self):
        assert self.languages.status() == {"state": "off"}
        self.translation.mkdir(parents=True)
        (self.translation / "status.json").write_text("garbage")
        assert self.languages.status() == {"state": "off"}
        (self.translation / "status.json").write_text('{"state":"ready","bundles":1}')
        assert self.languages.status() == {"state": "ready", "bundles": 1}


class TestPacksReadOnce:
    def test_a_pack_is_read_again_only_when_its_file_changes(self, tmp_path, monkeypatch):
        # Counting a pack's texts reads all of it: the next run takes the count from beside the choice.
        shipped, translation = tmp_path / "shipped", tmp_path / "translation"
        shipped.mkdir()
        (shipped / "pt-BR.json").write_bytes(pack(game={"a": "x", "b": "y"}))
        read = []
        read_pack_once = bunker_language.read_pack
        monkeypatch.setattr(bunker_language, "read_pack", lambda *a, **k: read.append(1) or read_pack_once(*a, **k))

        def next_run():
            pod_file_cache._values.clear()  # as a run that has read nothing yet
            return Languages(translation, shipped, tmp_path / "data" / "language.json").packs()

        first = next_run()
        assert [(p.source, p.language, p.name, p.version, p.texts, p.path) for p in first] == [
            ("shipped", "pt-BR", "Português", "1", 2, shipped / "pt-BR.json")
        ]
        assert next_run() == first
        assert len(read) == 1
        (shipped / "pt-BR.json").write_bytes(pack(game={"a": "x", "b": "y", "c": "z"}))
        assert [p.texts for p in next_run()] == [3]
        assert len(read) == 2
        # What is kept is only a shortcut: damaged, the packs are read as before.
        (tmp_path / "data" / "language-packs.json").write_text('{"shipped/pt-BR.json": [1, ["x"]]}', encoding="utf-8")
        assert [p.texts for p in next_run()] == [3]
        # Without a place for the choice nothing is kept.
        assert [p.texts for p in Languages(translation, shipped).packs()] == [3]
