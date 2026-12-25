"""The Archive's music: the titles the soundtrack albums give, on the tracks they were matched to."""

import sqlite3
from contextlib import closing
from pathlib import Path

import bunker_text
import jinja2
import pytest
from archive import index, soundtrack, track_titles
from archive.content import Archive

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def _reset_bunker_text():
    yield
    bunker_text.use(None)


@pytest.fixture
def archive(tmp_path):
    with closing(sqlite3.connect(tmp_path / "archive.db")) as db, db:
        db.executescript(index.TABLES)
        db.executemany(
            "INSERT INTO music VALUES (?, ?, ?)",
            [
                (track, part, f"audio/bgm/bgm_{track}_{part}.assetbundle")
                for track, part in (("4050", 1), ("2126", 2), ("2147", 2), ("3010", 1), ("9001", 1), ("9001", 2))
            ],
        )
        db.execute("INSERT INTO music_use VALUES ('2126', 6, 0, 'Battle')")
        db.execute("INSERT INTO music VALUES ('6118', 2, 'audio/bgm/bgm_6118_2.assetbundle')")
    return Archive(tmp_path / "archive.db", tmp_path)


def test_every_track_has_one_title():
    pieces = [piece for _, _, _, pieces in track_titles.ALBUMS for piece in pieces]
    listed = [track for piece in pieces for track in piece[3].split()]
    assert len(listed) == len(set(listed)) == 342
    assert all(track.isdigit() and len(track) == 4 for track in listed)
    assert len(pieces) == 129
    assert all(name and japanese for name, _, japanese, _ in pieces)
    # A game is named in both languages or not at all.
    assert all(bool(game) == bool(game_ja) for _, game, game_ja, _ in track_titles.ALBUMS)


def test_titles_follow_the_language():
    assert track_titles.title("4050") == "Hajimari (Beginning)"
    assert track_titles.title("4050", "fr") == "Hajimari (Beginning)"
    assert track_titles.title("4050", "ja") == "始マリ"
    assert track_titles.title("2110", "zh-Hans") == "Normandy"  # the albums give it no meaning
    assert track_titles.title("2126", "ja-JP") == "イニシエノウタ/郷愁"
    # Music from another game goes by that game's album.
    assert track_titles.title("3010") == "Birth of a Wish"
    assert track_titles.title("3010", "ja") == "生マレ出ヅル意思"
    assert track_titles.title("6068", "ja") == "Life Will Change"
    # Four pieces in one track go by all four.
    assert track_titles.title("2147") == "Medley (Kimyōna Michi / Yugamu Kotowari / Kokkai / Nayokaze)"
    assert track_titles.title("2147", "ja") == "メドレー (奇妙ナ路 / 歪ム理 / 告解 / 柔風)"
    assert "Kimyona Michi / Yugamu Kotowari / Kokkai / Nayokaze" in track_titles.names("2147")
    # Background sound is called that, with what is heard where that is known.
    assert track_titles.title("6109") == "Ambience"
    assert track_titles.title("6118") == "Ambience (Campfire)"
    # A track no album names, and the silence maps play.
    assert [track_titles.title(track) for track in ("5010", "9999")] == ["", ""]


def test_music_from_another_game_names_that_game():
    assert track_titles.source("3010") == "NieR:Automata"
    assert track_titles.source("3051") == "Drakengard 3"
    assert track_titles.source("3051", "ja") == "ドラッグ オン ドラグーン3"
    assert track_titles.source("6046", "fr") == "Final Fantasy XIV"
    # The game's own music, and a track no album names.
    assert [track_titles.source(track) for track in ("4050", "2126", "1088")] == ["", "", ""]


def test_tracks_are_filed_by_album_in_album_order():
    names = [name for name, _ in track_titles.albums()]
    assert names[0] == "NieR Re[in]carnation Original Soundtrack"
    assert names[-1] == "Ambience"
    assert dict(track_titles.albums())["Drakengard 3 Original Soundtrack"] == "Drakengard 3"
    assert track_titles.album("4050") == "NieR Re[in]carnation Original Soundtrack"
    assert track_titles.album("6118") == "Ambience"
    # The medley is titled and on no album; a track without a title is on none either.
    assert [track_titles.album(track) for track in ("2147", "5010")] == ["", ""]
    assert track_titles.order("4050") < track_titles.order("4020") < track_titles.order("3010") < track_titles.order("5010")


def test_a_title_is_found_without_its_long_vowel_marks_and_by_its_game():
    assert track_titles.names("2126") == ("Kyōshū", "Kyoshu", "Homesick", "イニシエノウタ/郷愁")
    assert track_titles.names("4050") == ("Hajimari", "Beginning", "始マリ")
    assert track_titles.names("3010") == ("Birth of a Wish", "生マレ出ヅル意思", "NieR:Automata")
    assert track_titles.names("6068") == ("Life Will Change", "Persona 5", "ペルソナ5")
    assert track_titles.names("5010") == ()


def test_the_music_list_names_what_the_albums_name(archive):
    tracks = {t["track"]: t for group in archive.music() for t in group["tracks"]}
    assert tracks["4050"]["title"] == "Hajimari (Beginning)"
    assert tracks["4050"]["source"] == "" and tracks["3010"]["source"] == "NieR:Automata"
    assert tracks["9001"]["title"] == "" and tracks["9001"]["source"] == "" and tracks["9001"]["names"] == ()
    bunker_text.use({"archive.music.track": "トラック {n}"}, language="ja")
    assert {t["track"]: t["title"] for group in archive.music() for t in group["tracks"]}["4050"] == "始マリ"


def test_the_player_shows_the_title_and_keeps_the_number(archive):
    groups, sources = soundtrack.tracks(archive, {"dialogue": {}}, {})
    rows = {row["key"]: row for group in groups for row in group["items"]}
    assert rows["2126"]["title"] == "Kyōshū (Homesick)"
    assert rows["2126"]["part_label"] == "Track\u00a02126 · 1\u00a0part"
    assert rows["2126"]["names"] == "Track 2126 Kyōshū Kyoshu Homesick イニシエノウタ/郷愁"
    assert rows["3010"]["title"] == "Birth of a Wish"
    assert rows["3010"]["part_label"] == "Track\u00a03010 · NieR:Automata · 1\u00a0part"
    assert rows["9001"]["title"] == "Track 9001"
    assert rows["9001"]["part_label"] == "2 parts"
    assert rows["9001"]["names"] == "Track 9001"
    assert sources["2126", "2"] == "audio/bgm/bgm_2126_2.assetbundle"


def test_the_plain_list_shows_the_title_and_keeps_the_number(archive):
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(ROOT / "android/app/src/main/python/archive/templates")),
        autoescape=True,
        undefined=jinja2.StrictUndefined,
    )
    env.globals.update(t=bunker_text.t, t_count=bunker_text.t_count, snd=lambda path: "/media/audio/" + path)
    html = env.get_template("_music_tracks.html").render(groups=archive.music())
    assert '<strong>Hajimari (Beginning) <span class="note number">Track 4050</span></strong>' in html
    assert 'data-title="Hajimari (Beginning)"' in html
    assert '<strong>Birth of a Wish <span class="note number">Track 3010 · NieR:Automata</span></strong>' in html
    assert "<strong>Track 9001</strong>" in html
    assert 'data-title="Track 9001 · part 2"' in html
    # The list of places still goes by the number.
    assert "<strong>Kyōshū (Homesick)" in html


def test_the_player_lists_an_album_in_album_order(archive):
    groups, _ = soundtrack.tracks(archive, {"dialogue": {}}, {})
    shelves = {shelf["name"]: shelf for shelf in soundtrack.albums(groups)}
    assert list(shelves) == [
        "NieR Re[in]carnation Original Soundtrack",
        "NieR Re[in]carnation Original Soundtrack: The People and the World",
        "NieR:Automata Original Soundtrack",
        "Ambience",
        "Other",
    ]
    assert shelves["NieR:Automata Original Soundtrack"]["short"] == "NieR:Automata"
    assert [item["key"] for item in shelves["Other"]["items"]] == ["2147", "9001"]
    # An album's page lists its tracks under the album's name; an unknown album is the whole list.
    key = shelves["Ambience"]["key"]
    page = soundtrack.listing(groups, {"album": key})
    assert page["album"] == key and [(row["key"], row["section"]) for row in page["rows"]] == [("6118", "Ambience")]
    assert len(soundtrack.listing(groups, {"album": "99"})["rows"]) == 6


def test_the_first_page_shows_albums_with_the_games_own_crossover_art(archive):
    groups, _ = soundtrack.tracks(archive, {"dialogue": {}}, {})
    seen = []
    rows = soundtrack.album_plates(groups, lambda path: seen.append(path) or "/ja/" in path)
    assert [row["label"] for row in rows] == ["NieR Re[in]carnation", "Other games", "Not on an album"]
    automata = rows[1]["tiles"][0]
    assert automata["name"] == "NieR:Automata" and automata["detail"] == "1 track"
    # The English banner is asked for first; this game copy has only the Japanese one.
    assert seen[:2] == ["ui/quest/en/banner/event_banner_500.assetbundle", "ui/quest/ja/banner/event_banner_500.assetbundle"]
    assert automata["art"] == "ui/quest/ja/banner/event_banner_500.assetbundle" and automata["part"] == "upper"
    assert automata["href"] == "/music?album=" + next(s["key"] for s in soundtrack.albums(groups) if s["game"])
    # This game's own albums have no such picture.
    assert rows[0]["tiles"][0]["part"] == ""
    assert soundtrack.album_plates(groups)[1]["tiles"][0]["part"] == ""


def test_an_album_card_shows_its_cover_where_the_file_is(archive, monkeypatch):
    assert track_titles.cover("NieR:Automata Original Soundtrack") == "albums/automata.jpg"
    assert track_titles.cover("Ambience") == track_titles.cover("") == ""
    # Every album has a cover of its own, and what is no album has none.
    covers = [track_titles.cover(album) for album, _ in track_titles.albums()]
    assert len(set(covers) - {""}) == sum("Original Soundtrack" in album for album, _ in track_titles.albums()) == 12
    # The covers come with the Archive: each is a JPEG picture among its own files.
    assert all(soundtrack.covered(cover) and (soundtrack.STATIC / cover).read_bytes()[:3] == b"\xff\xd8\xff" for cover in covers if cover)
    assert len(list((soundtrack.STATIC / "albums").iterdir())) == 12
    groups, _ = soundtrack.tracks(archive, {"dialogue": {}}, {})
    monkeypatch.setattr(soundtrack, "covered", lambda file: file == "albums/automata.jpg")
    rows = soundtrack.album_plates(groups)
    assert rows[1]["tiles"][0]["cover"] == "albums/automata.jpg" and rows[1]["lines"] == 1
    assert [tile["cover"] for tile in rows[0]["tiles"] + rows[2]["tiles"]] == ["", "", "", ""]
    assert not soundtrack.covered("") and not soundtrack.covered("albums/none.jpg")
    source = (ROOT / "android/app/src/main/python/archive/templates/collection.html").read_text(encoding="utf-8")
    assert '<img class="af-visual af-cover" src="{{ asset(cover) }}"' in source


def test_the_classic_page_lists_the_tracks_by_album(archive):
    sections = soundtrack.album_sections(archive.music())
    assert [(section["name"], [track["track"] for track in section["tracks"]]) for section in sections] == [
        ("NieR Re[in]carnation Original Soundtrack", ["4050"]),
        ("NieR Re[in]carnation Original Soundtrack: The People and the World", ["2126"]),
        ("NieR:Automata Original Soundtrack", ["3010"]),
        ("Ambience", ["6118"]),
        ("Other", ["2147", "9001"]),
    ]
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(ROOT / "android/app/src/main/python/archive/templates"), autoescape=True)
    env.globals.update(t=bunker_text.t, t_count=bunker_text.t_count, snd=str)
    html = env.get_template("_music_tracks.html").render(groups=sections)
    assert html.index("NieR:Automata Original Soundtrack") < html.index("Birth of a Wish") < html.index("Ambience")
    # The page offers both groupings and marks the one shown.
    source = (ROOT / "android/app/src/main/python/archive/templates/music.html").read_text(encoding="utf-8")
    assert '<a href="/music?tab=albums"{% if tab|default("") == "albums" %} class="on"{% endif %}>' in source
