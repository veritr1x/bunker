#!/usr/bin/env python3
"""The Archive: stories the game draws live, played from their timeline (archive/live_scenes.py)."""

import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from archive import index, live_scenes
from archive.app import create_app
from archive.content import Archive
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
PLAY = "/story/vid/010010/play"
ART = "2d/ev/ev0100100101/texture/ev0100100101_c01.assetbundle"
TIMELINE = [
    {
        "part": "ev0100100101",
        "end": 5.0,
        "layers": [
            {"art": "wide", "on": [[2, 5]], "fade": [[2, 0], [3, 1]], "at": [0, 0, 13.333, 7.5]},
            {"art": ART, "on": [[0, 3]]},
            {"on": [[4, 5]]},
            {"on": [[4, 5]], "white": True},
            {"art": "glow", "on": [[0, 5]], "blend": "add"},
        ],
        "cues": [[1.0, ["A_1", "A_2"]], [2.5, ["GONE"]]],
        "music": [[0, [["2030_2", 0.5], ["9999_1", 0.5]], 0]],
        "sounds": [[2.0, "audio/gamese/se_cave.assetbundle", 1, 0.4, 1.5]],
        "grey": [[0, 1], [2, 0]],
    },
    {"part": "ev0100100401", "end": 5.0, "layers": [{"art": ART, "on": [[0, 5]]}], "cues": [[1.0, ["GONE"]]]},
]
MEMORY = [
    {"part": "ec00600101", "end": 4.0, "layers": [{"art": ART, "on": [[0, 4]]}]},
    {
        "part": "ec00600104",
        "end": 4.0,
        "layers": [{"art": ART, "on": [[0, 4]]}],
        "cues": [[0.5, ["EID_a01040_2010g_1"]], [2, ["EID_a01040_2030g_1"]]],
    },
]


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(live_scenes, "table", lambda: {"vid/010010": TIMELINE, "eid/a01040": MEMORY})
    with closing(sqlite3.connect(tmp_path / "archive.db")) as db, db:
        db.executescript(index.TABLES)
        db.executemany(
            "INSERT INTO scene VALUES (?, 'event', 'vid', NULL, NULL, ?, ?, 1, ?)",
            [(7, "010010", "1010g", 2), (8, "010020", "1010g", 1)],
        )
        db.execute("INSERT INTO scene VALUES (9, 'dark', 'eid', NULL, NULL, 'a01040', '1010g', 1, 3)")
        db.executemany(
            "INSERT INTO line VALUES (9, ?, ?, NULL, ?, NULL)",
            [(n, key, f"EID_a01040_{key}g_1") for n, key in enumerate(("1010", "1020", "2005", "2010", "2020", "2030", "2040"))],
        )
        db.executemany(
            "INSERT INTO line VALUES (?, ?, ?, ?, ?, ?)",
            [
                (7, 0, "The <b>prince</b> & I.", "voice/en/a_1.assetbundle", "A_1", "Levania"),
                (7, 1, "A beat.", None, "A_2", None),
                (8, 0, "Elsewhere.", None, "B_1", None),
            ],
        )
        db.execute("INSERT INTO music VALUES ('2030', 2, 'audio/bgm/bgm_2030_2.assetbundle')")
        db.execute("INSERT INTO story_group VALUES ('vid', '010010', 'Record: Stronghold'), ('vid', '010020', 'Record: Other')")
    return tmp_path


@pytest.fixture
def client(folder, monkeypatch):
    monkeypatch.setattr(index, "is_current", lambda *a: True)
    convert = {"decode": lambda *a: "", "sound": lambda *a: ""}
    return lambda **kw: TestClient(create_app(folder, folder / "master", folder, ROOT / "overlays/python/web/static", **{**convert, **kw}))


def reel(html):
    return json.loads(re.search(r'id="reel">(.*?)</script>', html, re.DOTALL)[1])


class TestParts:
    def test_joins_the_timeline_with_the_words_voices_and_music(self, folder):
        (part,) = live_scenes.parts(Archive(folder / "archive.db", folder), "vid", "010010")  # a part without any line is left out
        assert part["cues"] == [
            [
                1.0,
                [
                    {"text": "The prince &amp; I.", "speaker": "Levania", "voice": "voice/en/a_1.assetbundle"},
                    {"text": "A beat.", "speaker": "", "voice": ""},
                ],
            ]
        ]
        assert part["count"] == 2
        assert part["music"] == [[0, [["audio/bgm/bgm_2030_2.assetbundle", 0.5]], 0]]  # only the track that is there
        assert part["cover"] == ART  # the picture it opens with, not the one furthest back

    def test_pictures_are_placed_as_the_games_camera_sees_them(self, folder):
        wide, full, black, white, glow = live_scenes.parts(Archive(folder / "archive.db", folder), "vid", "010010")[0]["layers"]
        assert wide["box"] == [0, 0, 100, 100]
        left, top, width, height = full["box"]
        assert left < 0 and top < 0 and left + width > 100 and top + height > 100  # its edges are cut off
        assert black["art"] == white["art"] == ""
        assert [x["look"] for x in (full, black, white, glow)] == ["", "", "white", "add"]

    def test_lines_the_games_timeline_leaves_out_are_read_in_their_place(self, folder):
        found = live_scenes.parts(Archive(folder / "archive.db", folder), "eid", "a01040")
        said = [[[time, [line["text"] for line in lines]] for time, lines in part["cues"]] for part in found]
        assert said == [[[live_scenes.CHAPTER_CUE, ["1010", "1020"]]], [[0.5, ["2005", "2010", "2020"]], [2, ["2030", "2040"]]]]
        assert [part["number"] for part in found] == [1, 2]

    def test_a_story_without_a_timeline_has_no_parts(self, folder):
        assert not live_scenes.available("vid", "010020")
        assert live_scenes.parts(Archive(folder / "archive.db", folder), "vid", "010020") == []


class TestPage:
    def test_plays_from_the_storys_own_page(self, client):
        site = client()
        assert f'href="{PLAY}"' in site.get("/story/vid/010010").text
        assert "/play" not in site.get("/story/vid/010020").text
        page = site.get(PLAY)
        assert page.status_code == 200
        (part,) = reel(page.text)
        assert part["cues"][0][1][0]["voice"].startswith("/media/audio/voice/en/a_1.assetbundle")
        assert part["music"][0][1][0][0].startswith("/media/audio/audio/bgm/")
        assert part["layers"][1]["art"].startswith("/media/image/view/2d/ev/")
        ((time, url, *rest),) = part["sounds"]
        assert (time, rest) == (2.0, [1, 0.4, 1.5]) and url.startswith("/media/audio/audio/gamese/se_cave.assetbundle")
        assert part["grey"] == [[0, 1], [2, 0]]
        assert "stage.js" in page.text and 'max="2"' in page.text

    def test_text_cannot_close_the_script_it_travels_in(self, client, folder):
        with closing(sqlite3.connect(folder / "archive.db")) as db, db:
            db.execute("UPDATE line SET speaker='</script><b>' WHERE key='A_1'")
        assert reel(client().get(PLAY).text)[0]["cues"][0][1][0]["speaker"] == "</script><b>"

    def test_without_sound_the_words_still_play(self, client):
        (part,) = reel(client(sound=None).get(PLAY).text)
        assert part["cues"][0][1][0]["voice"] == ""
        assert part["music"] == [[0, [], 0]] and part["sounds"] == []

    def test_only_records_have_the_games_film_noise(self, client):
        site = client()
        assert "ev_noise" in site.get(PLAY).text
        page = site.get("/story/eid/a01040/play")
        assert page.status_code == 200 and "ev_noise" not in page.text

    @pytest.mark.parametrize("path", ["/story/vid/010020/play", "/story/eid/010010/play", "/story/nope/010010/play"])
    def test_anything_else_is_not_found(self, client, path):
        assert client().get(path).status_code == 404

    def test_needs_the_pictures(self, client):
        site = client(decode=None)
        assert site.get(PLAY).status_code == 404
        assert PLAY not in site.get("/story/vid/010010").text

    def test_the_classic_look_keeps_its_own_page(self, client):
        site = client()
        site.cookies.set("lunar_design", "classic")
        answer = site.get(PLAY, follow_redirects=False)
        assert (answer.status_code, answer.headers["location"]) == (307, "/story/vid/010010")


class TestTable:
    """The file scripts/live_scenes.py writes."""

    STORIES = json.loads(live_scenes.TABLE.read_text(encoding="utf-8"))

    def test_every_part_can_be_played(self):
        assert self.STORIES
        for name, parts in self.STORIES.items():
            assert re.fullmatch(r"vid/\d{6}|[el]id/[a-z]\d{5}", name)
            for part in parts:
                times = [time for time, _ in part.get("cues", [])]
                assert times or name.startswith("eid/"), part["part"]  # only a Dark Memory is read without a timeline
                for signals in (times, *([time for time, *_ in part.get(what, [])] for what in ("music", "sounds", "grey"))):
                    assert signals == sorted(signals) and all(0 <= time <= part["end"] for time in signals), part["part"]
                assert any(x.get("art") for x in part["layers"]), part["part"]
                for _, path, kind, level, _ in part.get("sounds", []):
                    assert path.endswith(".assetbundle") and kind in (0, 1, 2) and 0 <= level <= 1, part["part"]
                for layer in part["layers"]:
                    assert all(start < stop for start, stop in layer["on"])
                    keys = layer.get("fade", [])
                    assert keys == sorted(keys, key=lambda k: k[0]) and all(0 <= alpha <= 1 for _, alpha in keys)

    def test_holds_no_words_of_the_game(self):
        keys = [key for parts in self.STORIES.values() for part in parts for _, said in part.get("cues", []) for key in said]
        assert len(keys) == len(set(keys))
        assert all(re.fullmatch(r"([VEL]ID|vid)_[0-9A-Za-z_]+", key) for key in keys)


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
