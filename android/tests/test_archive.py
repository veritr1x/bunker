"""The Archive: scene ordering, text cleanup, safe markup, and (with a dump) a full index build.

The parsing tests need nothing but the repository. Set ARCHIVE_DUMP to an
extracted revisions/0 folder and ARCHIVE_MASTER to 20240404193219.bin.e to also
build the index from real game files and open every page. Needs lz4,
pycryptodome and msgpack; the page test also needs fastapi and jinja2.
"""

import contextlib
import json
import os
import re
import shutil
import sqlite3
import struct
import tempfile
import zipfile
from pathlib import Path

import bunker_text
import jinja2
import pytest
from archive import app_movies, index
from archive.app import create_app
from archive.app_movies import AppMovies
from archive.content import Archive, plain, prose, quoted, rich
from archive.exhibits import collection
from archive.media import Models
from archive.regions import CHOICE, art_variants, event_bundles, event_campaign
from archive.schedule import LAUNCH, Schedule, away, span
from archive.search_index import build_search_index
from archive.words import resolve, said
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]


class TestStoryPack:
    @pytest.fixture(autouse=True)
    def _reset_bunker_text(self):
        yield
        bunker_text.use(None)

    def test_switch_live_pack_on_existing_index(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            catalogue, active = root / "index.db", root / "active.json"
            key = "PID_a000_0010_00100_01010_1"
            choice = "MID_a000_0040_00300_00040_0"
            with sqlite3.connect(catalogue) as db:
                db.executescript("""
                    CREATE TABLE scene(id INTEGER PRIMARY KEY, area, kind, season, chapter, grp, name, sort, lines);
                    CREATE TABLE line(scene, seq, text, voice, key, speaker);
                    CREATE TABLE story_group(kind, grp, title);
                    CREATE TABLE text(key PRIMARY KEY, value, folder);
                    INSERT INTO scene VALUES (1, 'main', 'main', 1, 1, 'a000', 'Prologue', 1, 4);
                    INSERT INTO story_group VALUES ('main', 'a000', 'Chapter 1');
                    INSERT INTO text VALUES ('weapon.story.1', 'Original story', 'weapon');
                """)
                db.executemany(
                    "INSERT INTO line VALUES (1, ?, ?, 'voice', ?, 'Mama')",
                    [
                        (1, "Stone towers above", key),
                        (2, "Try speaking", choice),
                        (3, "Regional fallback", "absent"),
                        (4, "Keep me", "invalid"),
                    ],
                )
                build_search_index(db)
            db.close()
            archive = Archive(catalogue, root)
            original = catalogue.read_bytes()
            assert archive._record_texts("weapon.story.") == {"weapon.story.1": "Original story"}
            for pack in (
                {
                    "game": {
                        key: "Tours de pierre",
                        key.lower(): "wrong case",
                        choice: r"Essayer\nde parler:<TAP>",
                        "invalid": "bad\nvalue",
                        "weapon.story.1": "Une pierre",
                    }
                },
                {
                    "language": "fr",
                    "bunker": {"common.close": "Fermer"},
                    "game": {key: "Tours de pierre", choice: "Essayer<br>de parler", "invalid": "", "weapon.story.1": "Une pierre"},
                },
            ):
                active.write_text(json.dumps(pack), encoding="utf-8")
                bunker_text.reload(active)
                scene = archive.scene(1)
                assert [row["text"] for row in scene["lines"]] == ["Tours de pierre", "Essayer\nde parler", "Regional fallback", "Keep me"]
                assert (scene["lines"][0]["voice"], scene["lines"][0]["speaker"]) == ("voice", "Mama")
                assert archive.scenes(area="main")[0]["preview"] == "Tours de pierre"
                assert archive.sub_groups("main")[0]["preview"] == "Tours de pierre"
                assert archive._record_texts("weapon.story.")["weapon.story.1"] == "Une pierre"
                assert archive.search("pierre")["lines"][0]["text"] == "Tours de pierre"
                assert archive.search("pierre")["records"][0]["value"] == "Une pierre"
                assert not (archive.search("Stone")["lines"])
            active.unlink()
            bunker_text.reload(active)
            assert archive.scene(1)["lines"][0]["text"] == "Stone towers above"
            assert archive.search("Stone")["lines"][0]["text"] == "Stone towers above"
            assert archive._record_texts("weapon.story.")["weapon.story.1"] == "Original story"
            assert catalogue.read_bytes() == original


class TestLocalText:
    """Japanese and Korean names and story lines, for pages shown in the game's language."""

    def test_indexes_names_and_the_story_lines_of_other_languages(self):
        with tempfile.TemporaryDirectory() as folder:
            assetbundle = Path(folder)
            for lang, area in (("ja", "possession"), ("ko", "mission"), ("ja", "main"), ("ru", "possession")):
                (assetbundle / "text" / lang / area).mkdir(parents=True, exist_ok=True)
                (assetbundle / "text" / lang / area / "a.assetbundle").write_bytes(b"")
            (assetbundle / "text/ja/possession/._a.assetbundle").write_bytes(b"")  # macOS copy junk
            words = {
                "ja/possession": "// header\nconsumable_item.name.117004:1202110\u671fx\n",
                "ko/mission": "mission.name.1:\uc218\ub77d\n",
                "ja/main": "story.line.1:\u3042\n",
            }

            def read(bundle, root):
                if bundle.name.startswith("._"):
                    raise ValueError("not a bundle")
                return [("a", words[bundle.parent.relative_to(root / "text").as_posix()])]

            names = [("ja", "consumable_item.name.117004", "1202110期x"), ("ko", "mission.name.1", "수락")]
            line = ("ja", "story.line.1", "あ")
            # A Japanese index has its own story lines already; an older index lacks only the lines.
            for how, found in (({"base": "en"}, [names[0], line, names[1]]), ({"base": "ja"}, names), ({"story_only": True}, [line])):
                db = sqlite3.connect(":memory:")
                db.execute("CREATE TABLE text_local(lang TEXT, key TEXT, value TEXT, PRIMARY KEY(lang, key))")
                index.index_local_text(db, assetbundle, read=read, **how)
                assert sorted(db.execute("SELECT lang, key, value FROM text_local")) == found


class TestReaderLanguages:
    """A scene read and heard in the game language its reader chose (regions.CHOICE)."""

    @pytest.fixture(autouse=True)
    def _reset_bunker_text(self):
        yield
        bunker_text.use(None)

    @staticmethod
    def archive(root, banner=17):
        for folder in ("text/en", "text/ja", "voice/en", "voice/ja"):
            (root / "assetbundle" / folder).mkdir(parents=True)
        (root / "assetbundle/voice/ja/a.assetbundle").write_bytes(b"")
        with sqlite3.connect(root / "index.db") as db:
            db.executescript("""
                CREATE TABLE meta(key PRIMARY KEY, value);
                CREATE TABLE scene(id INTEGER PRIMARY KEY, area, kind, season, chapter, grp, name, sort, lines);
                CREATE TABLE line(scene, seq, text, voice, key, speaker);
                CREATE TABLE text(key PRIMARY KEY, value, folder);
                CREATE TABLE text_local(lang, key, value, PRIMARY KEY(lang, key));
                INSERT INTO scene VALUES (1, 'main', 'main', 1, 1, 'a000', 'Prologue', 1, 2);
                INSERT INTO line VALUES (1, 1, 'Hello', 'voice/en/a.assetbundle', 'k1', 'Mama');
                INSERT INTO line VALUES (1, 2, 'Only English', 'voice/en/b.assetbundle', 'k2', 'Girl');
                INSERT INTO text VALUES ('actor.object.name.1', 'Mama', 'actor');
                INSERT INTO text_local VALUES ('ja', 'k1', 'こんにちは'), ('ja', 'actor.object.name.1', 'ママ');
            """)
            rows = [{"MomBannerId": 1, "DestinationDomainType": 21, "DestinationDomainId": banner}]
            db.execute("INSERT INTO meta VALUES ('master:m_mom_banner', ?)", (json.dumps(rows),))
        db.close()
        return Archive(root / "index.db", root)

    @staticmethod
    def read(archive, choice):
        token = CHOICE.set(choice)
        try:
            return [(row["text"], row["voice"], row["speaker"]) for row in archive.scene(1)["lines"]]
        finally:
            CHOICE.reset(token)

    ENGLISH = (("Hello", "voice/en/a.assetbundle", "Mama"), ("Only English", "voice/en/b.assetbundle", "Girl"))
    # A line the other language lacks stays as the index has it.
    JAPANESE = (("こんにちは", "voice/ja/a.assetbundle", "ママ"), ENGLISH[1])

    def test_text_and_voice_are_chosen_apart(self, tmp_path):
        archive = self.archive(tmp_path)
        for choice in (None, ("", ""), ("en", "en"), ("ru", "../x")):
            assert self.read(archive, choice) == list(self.ENGLISH)
        assert self.read(archive, ("ja", "ja")) == list(self.JAPANESE)
        assert self.read(archive, ("ja", "")) == [(*self.JAPANESE[0][:1], self.ENGLISH[0][1], "ママ"), self.ENGLISH[1]]
        assert self.read(archive, ("", "ja")) == [("Hello", "voice/ja/a.assetbundle", "Mama"), self.ENGLISH[1]]
        assert archive.languages("text") == archive.languages("voice") == ("en", "ja")

    def test_korean_is_read_but_never_heard(self, tmp_path):
        archive = self.archive(tmp_path)
        for family in ("text", "voice"):
            (tmp_path / "assetbundle" / family / "ko").mkdir()
        (tmp_path / "assetbundle" / "voice" / "ko" / "a.assetbundle").write_bytes(b"")
        assert archive.languages("text") == ("en", "ja", "ko")
        assert archive.languages("voice") == ("en", "ja")
        assert self.read(archive, ("", "ko")) == list(self.ENGLISH)
        # Files without voice/ja: Japanese is heard from voice/ko, the same dub.
        (tmp_path / "assetbundle" / "voice" / "ja" / "a.assetbundle").unlink()
        (tmp_path / "assetbundle" / "voice" / "ja").rmdir()
        assert archive.languages("voice") == ("en", "ja")
        assert self.read(archive, ("", "ja")) == [("Hello", "voice/ko/a.assetbundle", "Mama"), self.ENGLISH[1]]

    def test_search_and_story_titles_follow_the_text(self, tmp_path):
        archive = self.archive(tmp_path)
        with sqlite3.connect(tmp_path / "index.db") as db:
            db.executescript("""
                CREATE TABLE story_group(kind, grp, title);
                INSERT INTO story_group VALUES ('main', 'a000', 'Mama');
            """)
            build_search_index(db)
        db.close()
        token = CHOICE.set(("ja", ""))
        try:
            found = archive.search("こんにち")["lines"]
            assert [(row["text"], row["title"]) for row in found] == [("こんにちは", "ママ")]
            assert archive.search("Hello")["lines"] == []
            assert archive.group_title("main", "a000") == "ママ"
        finally:
            CHOICE.reset(token)
        assert [row["text"] for row in archive.search("Hello")["lines"]] == ["Hello"]
        assert archive.group_title("main", "a000") == "Mama"

    def test_the_japanese_game_starts_in_japanese(self, tmp_path):
        archive = self.archive(tmp_path, banner=10)
        assert self.read(archive, ("", "")) == list(self.JAPANESE)
        assert self.read(archive, ("en", "en")) == list(self.ENGLISH)
        assert self.read(archive, None) == list(self.ENGLISH)  # the index itself is built in its own language

    def test_a_language_pack_does_not_translate_a_chosen_language(self, tmp_path):
        archive = self.archive(tmp_path)
        bunker_text.use(None, game={"k1": "Bonjour"})
        assert self.read(archive, ("", ""))[0][0] == "Bonjour"
        assert self.read(archive, ("ja", ""))[0][0] == "こんにちは"

    def test_a_movie_cut_follows_both(self, tmp_path):
        archive = self.archive(tmp_path)
        files = {"mm1_envoice_entext": 1, "mm1_javoice_entext": 2, "mm1_ja": 3}
        for choice, cut in ((("", ""), 1), (("en", "ja"), 2), (("ja", "en"), 3)):
            token = CHOICE.set(choice)
            try:
                assert archive.pick_movie("mm1", files) == cut
            finally:
                CHOICE.reset(token)


class TestParsing:
    def test_schedule_dates(self):
        assert span(1627509600000, 1631066399000)["label"] == "28 Jul 2021 – 8 Sep 2021"
        assert span(1598925600000, 1630375199000)["label"] == "Launch – 31 Aug 2021"  # began before global launch
        assert span(90000000, 253370854800000)["label"] == "From launch, no end"
        assert not (span(2217758400000, 2218881599000)["ran"])  # a placeholder date after the service

    def test_schedule_counts_take_singular_and_plural(self):
        day = 86400000
        for n, words in ((1, ("1 gem", "Away 1 day: 1 day of rewards")), (30, ("30 gems", "Away 30 days: 30 days of rewards"))):
            tables = {
                "m_comeback_campaign": [
                    {
                        "ComebackCampaignId": 1,
                        "ComebackJudgeDayCount": n,
                        "GrantCampaignTermDayCount": n,
                        "ComebackJudgeStartDatetime": LAUNCH + day,
                        "ComebackJudgeEndDatetime": LAUNCH + 2 * day,
                    }
                ]
            }
            s = Schedule(lambda table, tables=tables: tables.get(table, []), lambda prefix: {}, lambda path: False)
            comeback = next(x for x in s.other() if x["key"] == "comeback")
            assert (resolve(s.price({"PriceType": 2, "Price": n})), resolve(comeback["items"][0]["title"])) == words

    def test_chapter_titles_follow_the_text_id_across_regions(self):
        chapters = [
            {
                "EventQuestChapterId": i,
                "NameEventQuestTextId": 993,
                "BannerAssetId": 0,
                "EventQuestSequenceGroupId": 0,
                "StartDatetime": 1,
                "EndDatetime": 2,
                "EventQuestType": 1,
                "DisplaySortOrder": 1,
            }
            for i in range(400014, 400018)
        ]
        texts = {"quest.event.chapter_title.400015": "Crossover Commemoration Once Per Day Quest"}
        for label in ("Golden Week Challenge Quest", "ゴールデンウィークチャレンジクエスト"):
            if label != "Golden Week Challenge Quest":
                texts["quest.event.chapter_title.993"] = label
            schedule = Schedule(lambda name: chapters if name == "m_event_quest_chapter" else [], lambda prefix: texts, lambda path: False)
            assert [item["title"] for group in schedule.events() for item in group["items"]] == [label] * 4

    def test_event_images_are_scoped_to_their_campaigns(self):

        chapters = [
            {
                "EventQuestChapterId": i,
                "NameEventQuestTextId": 400003,
                "BannerAssetId": 91101 + i - 400003 if i < 400010 else 930,
                "EventQuestSequenceGroupId": 0,
                "StartDatetime": 1,
                "EndDatetime": 2,
                "EventQuestType": 9,
                "DisplaySortOrder": 1,
            }
            for i in range(400003, 400011)
        ]
        native = "ui/quest/ja/banner/event_banner_91103.assetbundle"
        schedule = Schedule(
            lambda name: chapters if name == "m_event_quest_chapter" else [], lambda prefix: {}, lambda path: path == native
        )
        events = {row["id"]: row["art"] for group in schedule.events() for row in group["items"]}
        for ident in range(400003, 400010):
            assert events[ident] == (native if ident == 400005 else f"event_banner_{91101 + ident - 400003}.png")
        assert events[400010] == event_campaign(930).name
        # A native door alone should never replace the portrait.
        poster = "ui/quest/ja/banner/event_banner_930.assetbundle"
        door = "ui/quest/ja/mom_banner/event_mom_banner_930.assetbundle"
        for files, expected in [({door}, event_campaign(930).name), ({poster, door}, poster)]:
            schedule = Schedule(lambda name: chapters if name == "m_event_quest_chapter" else [], lambda prefix: {}, files.__contains__)
            assert schedule.find("events", 400010)["art"] == expected

    def test_campaign_home_banner_uses_the_door_strip(self):
        home = {
            "MomBannerId": 79,
            "DestinationDomainType": 23,
            "DestinationDomainId": 259,
            "BannerAssetName": "event_mom_banner_930",
            "StartDatetime": 1628175600000,
            "EndDatetime": 1629298799000,
        }
        for banner in (930, 91101):
            asset = home["BannerAssetName"] = f"event_mom_banner_{banner}"
            local = f"ui/mom_banner/ja/mom_banner_{asset}.assetbundle"
            door = f"ui/quest/ja/mom_banner/{asset}.assetbundle"
            for files, expected in [(set(), asset + ".png"), ({door}, door), ({local, door}, local)]:
                schedule = Schedule(lambda name: [home] if name == "m_mom_banner" else [], lambda prefix: {}, files.__contains__)
                assert schedule.find("banners", 79)["art"] == expected

    @staticmethod
    def _jp_marker():
        return {
            "MomBannerId": 27,
            "DestinationDomainType": 1,
            "DestinationDomainId": 34,
            "BannerAssetName": "limited_34",
            "StartDatetime": 1620000000000,
            "EndDatetime": 1621000000000,
        }

    def test_japanese_home_strips_prefer_native_art_and_keep_their_targets(self):
        marker = self._jp_marker()
        home = dict(marker, MomBannerId=99, DestinationDomainType=23, DestinationDomainId=739, BannerAssetName="event_mom_banner_529")
        native = "ui/mom_banner/ja/mom_banner_event_mom_banner_529.assetbundle"
        source = "ui/mom_banner/ja/mom_banner_event_mom_banner_508.assetbundle"
        for files, expected in [({native, source}, native), ({source}, source), (set(), "")]:
            s = Schedule(lambda name: [marker, home] if name == "m_mom_banner" else [], lambda prefix: {}, files.__contains__)
            card = s.find("banners", 99)
            assert card["art"] == expected and card["target"] == 739

    def test_restored_jp_home_cards_keep_their_dates_and_links(self):
        marker = self._jp_marker()
        dates = {"StartDatetime": 1623682800000, "EndDatetime": 1624892399000}
        homes = [marker]
        for key, domain, target, asset in (
            (42, 23, 178, "item_921"),
            (302, 2, 1037, "shop_mom_banner_985"),
            (312, 23, 683, "campaign_976"),
            (350, 23, 740, "event_mom_banner_994"),
        ):
            homes.append(dict(MomBannerId=key, DestinationDomainType=domain, DestinationDomainId=target, BannerAssetName=asset, **dates))
        tables = {
            "m_mom_banner": homes,
            "m_login_bonus": [dict(LoginBonusId=15, LoginBonusAssetName="login_bonus_921", **dates)],
            "m_shop": [dict(ShopId=1037, ShopType=1, NameShopTextId=109, ShopItemCellGroupId=1, **dates)],
        }
        notice = "ui/information/ja/banner.assetbundle"
        s = Schedule(lambda name: tables.get(name, []), lambda prefix: {}, lambda path: path == notice)
        assert s.find("banners", 312)["art"] == notice
        rows = [item for group in s.timeline() for item in group["items"]]
        expected = {
            "/schedule?tab=other#login": "home_item_921.png",
            "/schedule?tab=shops#shop-1037": "home_shop_985.png",
            "/schedule?tab=banners#banner-350": "home_event_994.png",
        }
        for link, art in expected.items():
            (row,) = [item for item in rows if item["link"] == link]
            assert row["art"] == art
            assert (row["start"], row["end"]) == (dates["StartDatetime"], dates["EndDatetime"])
            assert "15 Jun 2021" in resolve(row["home_date"]) and resolve(row["home_date"]).endswith(" JST")
        assert sum("home" in item for item in rows) == len(expected)

    def test_archive_summon_fallbacks_and_placeholder_dates(self):
        marker = self._jp_marker()
        home = dict(marker, MomBannerId=98, DestinationDomainId=22, BannerAssetName="limited_22", EndDatetime=1620000000000)
        s = Schedule(lambda name: [marker, home] if name == "m_mom_banner" else [], lambda prefix: {}, lambda path: False)
        assert not s.find("summons", 22)["ran"]
        assert s.art("ui/gacha/en/limited_12/banner.assetbundle") == "limited_12.png"
        assert s.art("ui/gacha/en/limited_70/mom_banner.assetbundle") == "limited_70.webp"
        assert s.art("ui/gacha/en/../limited_12/banner.assetbundle") == ""
        assert "September" in s.summon_title(69, "limited_69")
        assert "October" in s.summon_title(81, "limited_81")

    def test_summon_titles_fix_the_game_text(self):
        texts = {
            "gacha.title.limited_416": "Paid Only: Abstract Ruler Summons",
            "gacha.title.limited_418": "Automata Cameo Celebration Festival Summons",
        }
        s = Schedule(lambda table: [], lambda prefix: {k: v for k, v in texts.items() if k.startswith(prefix)}, lambda path: False)
        assert s.summon_title(416, "limited_416") == "Abstract Ruler Summons"  # the game text swaps 416 and 417
        assert s.summon_title(581001, "step_up_581001") == "Paid Only: Mechanical Hunter Multi-Step Summons"  # Japanese only
        assert s.summon_title(418, "limited_418") == "Automata Cameo Celebration Festival Summons"

    def test_main_scenes_by_season_chapter_and_scene(self):
        assert index.describe_scene("main", "main/season01", "MID_a120_3060g") == {
            "kind": "mid",
            "season": 1,
            "chapter": 12,
            "group": "a120",
            "sort": 30600,
        }
        pid = index.describe_scene("main", "main/season01", "PID_a120_3060g")
        assert (pid["chapter"], pid["sort"]) == (12, 30601)  # right after the matching MID scene
        assert index.describe_scene("main", "main/season02", "2201_003")["chapter"] == 1

    def test_other_scenes_group_by_code(self):
        found = index.describe_scene("sub", "sub/season01", "EID_a01040_1010g")
        assert (found["kind"], found["group"], found["season"]) == ("eid", "a01040", 1)
        assert index.describe_scene("side", "side", "SID_0000_0010g")["group"] == "0000"

    def test_lines_follow_their_numbers(self):
        keys = ["CID_a01040_1010g_00200_01040_1", "CID_a01040_1010g_00110_01040_1", "CID_a01040_1010g_00100_01040_1"]
        ordered = sorted(keys, key=lambda k: index.line_number(k, "CID_a01040_1010g"))
        assert ordered == keys[::-1]

    def test_clean_text(self):
        assert index.clean("\\nWhere am I?\\nWhy?:<TAP>") == "Where am I?\nWhy?"
        assert index.clean("Massive towers.<br><br>The Cage.") == "Massive towers.\n\nThe Cage."

    def test_markup_is_escaped_except_italics(self):
        assert rich("I <i>wasn't</i> human.\n<script>x</script> & <color=red>red</color>") == "I <i>wasn't</i> human.<br>x &amp; red"

    def test_italics_never_leak(self):
        assert rich("<i>Tap. Tap.") == "<i>Tap. Tap.</i>"
        assert rich("done</i> here") == "done here"

    def test_upper_case_italics_and_lone_brackets(self):
        assert rich("<I>Hush.</I> Hey Hina! <3") == "<i>Hush.</i> Hey Hina! &lt;3"
        assert rich("<i>charms.</I. As") == "<i>charms.</i>. As"  # a tag missing its ">"

    def test_a_broken_dash_tag_takes_its_colon_along(self):
        assert rich('A beat.:<style="Dash>') == plain('A beat.:<style="Dash">') == "A beat."
        assert rich('metal <style="Dash>――</style>on: metal') == "metal ――on: metal"

    def test_story_lines_reflow_but_deliberate_breaks_stay(self):
        # The game breaks lines for its narrow text box; mid-sentence breaks join, so the text fills any screen.
        assert (
            prose(
                "A dark monster finds a sad girl in The Cage. Wanting to become\n"
                "human, he offers to eat her dreams—though he did not know\n"
                "<i>why</i> he wants to be human."
            )
            == "A dark monster finds a sad girl in The Cage. Wanting to become human, he offers to eat her dreams—though he did not know "
            "<i>why</i> he wants to be human."
        )
        assert prose("for a rumor had spread of  \ntreasure hiding so") == "for a rumor had spread of treasure hiding so"
        assert (
            prose("■ [TOP SECRET] Capture and Destruction of\nYoRHa Units 8B, 22B, 64B\nSender: Commander")
            == "■ [TOP SECRET] Capture and Destruction of YoRHa Units 8B, 22B, 64B<br>Sender: Commander"
        )
        assert (
            prose("A statue appears. The bird\n—which I thought was a statue—begins to flap.")
            == "A statue appears. The bird —which I thought was a statue—begins to flap."
        )
        # A break after a sentence, before a symbol or a digit, and blank lines stay.
        assert prose("It is all right.\nShe smiles.") == "It is all right.<br>She smiles."
        assert prose("□ I am not a robot.\n↑ Click the box") == "□ I am not a robot.<br>↑ Click the box"
        assert prose("65726564206c6f6f6b73\n74696f6e20616e64") == "65726564206c6f6f6b73<br>74696f6e20616e64"
        assert prose("One.\n\nTwo") == "One.<br><br>Two"
        assert prose("Dear ■■■■■,\nThis year I want paint!") == "Dear ■■■■■,<br>This year I want paint!"  # a letter's greeting
        assert (
            prose("■ PS: Regarding restrictions on access of said information\nSender: Commander")
            == "■ PS: Regarding restrictions on access of said information<br>Sender: Commander"
        )  # a header line
        assert prose("■Confidential Mission Details\nSender: Operator 6O") == "■Confidential Mission Details<br>Sender: Operator 6O"
        assert (
            prose("I don't need to be an ■■■■■ so long as ■■■■■\nand ■■■■■ get ■■■■■.")
            == "I don't need to be an ■■■■■ so long as ■■■■■ and ■■■■■ get ■■■■■."
        )  # censored words, one sentence
        assert prose("in the end, scattered over the seas,\nAnd then") == "in the end, scattered over the seas, And then"

    def test_previews_are_plain_and_cut_at_a_word(self):
        assert plain("<align=center><i>There is someone\nI must see.</i>") == "There is someone I must see."
        assert plain("Everybody knows them, but nobody knows them well.", 30) == "Everybody knows them, but…"

    def test_chapters_follow_the_event_maps_that_play_them(self):
        maps = {
            "0201002001010c": [["MID_b010_0020g_00100_01060_1", 19008, 0]] * 3,
            "0202002001010c": [["MID_b110_0020g_00100_01060_1", 19008, 0]],
            "0201008011190c": [["MID_b080_0070_00400_01090_1", 0, 0]],  # an ending both routes play
            "0202008011190c": [["MID_b080_0070_00400_01090_1", 0, 0]],
            "0201003001010c": [["MID_a999_0010_00100_00040_0", 0, 0]],  # shared by many chapters
            "0201004001010c": [["MID_a999_0010_00100_00040_0", 0, 0]],
            "0202005001010c": [["MID_a999_0010_00100_00040_0", 0, 0]],
        }
        assert index.chapter_groups(maps) == {"b010": 102, "b110": 202, "b080": 108}

    def test_speakers_from_event_maps_then_the_voice_code(self):
        maps = {"m": [["S_x_00100_01060_1", 19008, 0], ["S_x_00200_01080_1", 2, 61]]}
        lines = [
            ("S_x_00100_01060_1", "S_x", "2"),
            ("S_x_00200_01080_1", "S_x", "2"),
            ("S_x_00300_01060_1", "S_x", "2"),  # same voice in the same scene
            ("S_y_00100_00050_0", "S_y", "2"),  # a system voice: never guessed
            ("S_x_00100_01060_1", "2201_001", "2"),
        ]  # a key from another file: not this line's
        names = {19008: "Hina", 2: "Mama", 61: "Soldier"}
        assert index.line_speakers(lines, maps, names) == {
            "s_x_00100_01060_1": "Hina",
            "s_x_00200_01080_1": "Soldier",
            "s_x_00300_01060_1": "Hina",
        }

    def test_stories_take_their_character_or_event_names(self):
        maps = {
            "character/0000008001001p": {"paths": ["sub)season01)cid_a02020_1010g"]},
            "endcontents/0008004000001n": {"paths": ["sub)season01)eid_a02020_1010g"]},
            "marathon/0001020001001n": {"paths": ["sub)season01)vid_001020_1"]},
            "side/0001008000001s": {"paths": ["side)sid_0010_0010g", "side)sid_9999_0010g"]},
            "side/0001019000001s": {"paths": ["side)sid_0000_0010g", "side)sid_9999_0010g"]},
        }
        master = {
            "m_event_quest_chapter": [
                {"EventQuestChapterId": 901, "NameEventQuestTextId": 1, "EventQuestSequenceGroupId": 1},
                {"EventQuestChapterId": 501, "NameEventQuestTextId": 2, "EventQuestSequenceGroupId": 2},
            ],
            "m_event_quest_sequence_group": [
                {"EventQuestSequenceGroupId": 1, "EventQuestSequenceId": 1},
                {"EventQuestSequenceGroupId": 2, "EventQuestSequenceId": 2},
            ],
            "m_event_quest_sequence": [{"EventQuestSequenceId": 1, "QuestId": 120001}, {"EventQuestSequenceId": 2, "QuestId": 200031}],
            "m_quest_scene": [{"QuestId": 120001, "EventMapNumberUpper": 8}, {"QuestId": 200031, "EventMapNumberUpper": 1020}],
            "m_event_quest_chapter_character": [{"EventQuestChapterId": 901, "CharacterId": 1008}],
        }
        texts = {"character.name.1008": "Rion", "character.name.1019": "Fio", "quest.event.chapter_title.2": "Record: Den of Madness"}
        assert index.story_titles(maps, master, texts) == {
            ("cid", "a02020"): "Rion",
            ("eid", "a02020"): "Rion",
            ("lid", "a02020"): "Rion",
            ("vid", "001020"): "Record: Den of Madness",
            ("sid", "0010"): "Rion",
            ("sid", "0000"): "Fio",
            ("sid", "9999"): "Other scenes",
        }

    def test_library_files_summaries_like_the_game(self):
        texts = {
            "story.Main.Quest.0002.0016.0305": "S2",
            "mqt.305p1": "The Bond's Beginning",
            "quest.main.chapter_number.2.1.2": "The Sun I: The Dawn",
            "quest.main.chapter_title.2.1.2": "Binding Magick",
            "quest.event.chapter.story.01.0002.0001": "E",
            "quest.event.chapter_title.501": "Record: Den of Madness",
            "quest.event.chapter.story.06.0001.0001": "C",
            "character.name.1008": "Rion",
            "limit.content.story.0130003": "L",
            "character.name.1019": "Fio",
            "content.story.0005003.000001": "D",
        }
        master = {
            "m_main_quest_chapter": [{"MainQuestChapterId": 16, "MainQuestRouteId": 2, "SortOrder": 2}],
            "m_main_quest_route": [{"MainQuestRouteId": 2, "SortOrder": 1}],
            "m_event_quest_chapter": [
                {
                    "EventQuestChapterId": 501,
                    "EventQuestType": 1,
                    "SortOrder": 2,
                    "NameEventQuestTextId": 501,
                    "EventQuestSequenceGroupId": 0,
                },
                {
                    "EventQuestChapterId": 901,
                    "EventQuestType": 6,
                    "SortOrder": 1,
                    "NameEventQuestTextId": 0,
                    "EventQuestSequenceGroupId": 0,
                },
                {
                    "EventQuestChapterId": 500001,
                    "EventQuestType": 11,
                    "SortOrder": 1,
                    "NameEventQuestTextId": 0,
                    "EventQuestSequenceGroupId": 7,
                },
            ],
            "m_event_quest_sequence_group": [{"EventQuestSequenceGroupId": 7, "EventQuestSequenceId": 7}],
            "m_event_quest_sequence": [{"EventQuestSequenceId": 7, "QuestId": 130003}],
            "m_event_quest_chapter_character": [
                {"EventQuestChapterId": 901, "CharacterId": 1008},
                {"EventQuestChapterId": 500001, "CharacterId": 1019},
            ],
        }
        maps = {"endcontents/0005003000001n": {"paths": ["sub)season01)eid_a01040_1010g"]}}
        got = {(section, heading, title, text) for section, heading, _, title, _, text, _ in index.library_entries(texts, master, maps)}
        assert got == {
            ("Season 2", "The Sun I: The Dawn · Binding Magick", "The Bond's Beginning", "S2"),
            ("Events", "Record: Den of Madness", "", "E"),
            ("Character Quests", "Rion", "", "C"),
            ("Recollections of Dusk", "Fio", "", "L"),
            ("Dark Memories", "a01040", "", "D"),
        }

    def test_3d_sets_only_convert_installed_allowlisted_folders(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            called = []

            def convert(folder, target):
                called.append(Path(folder))
                Path(target).write_bytes(b"glTF")

            models = Models(root, root / "cache", convert)
            rooms = root / "3d/background/unique"
            for key in ("bg007001", "fd900002", "bg000000"):
                (rooms / key).mkdir(parents=True)
                (rooms / key / f"{key}.assetbundle").touch()
            assert set(models.stages()) == {"bg007001", "fd900002"}
            assert Models(root, root / "cache", None).stages() == []
            assert not (models.has("bg007001"))
            for key in ("fd002003", "bg000000", "ch008001", "../bg007001"):
                with pytest.raises(FileNotFoundError):
                    models.environment(key)
            first = models.environment("bg007001")
            assert first.read_bytes() == b"glTF"
            assert models.environment("bg007001") == first
            assert called == [rooms / "bg007001"]
            # High detail asks for the same set beside it, in the folder the converter reads as full size.
            full = models.environment("bg007001", True)
            assert (full.parent.name, full.name, full.parent.parent) == ("full", first.name, first.parent)

    def test_models_cover_costumes_weapons_and_more(self):
        with tempfile.TemporaryDirectory() as folder:
            actors = Path(folder) / "3d" / "actor"
            for asset, bundle in (
                ("ch008001", "sk_ch008001"),
                ("wp001002", "sk_wp001002"),
                ("wp005528", "wp005528"),
                ("ch019051", "ch019051"),
                ("cm001001", "sk_cm001001"),
                ("mt002001", "sk_mt002001"),
                ("mt002004", "mt002004"),
                ("mt042001", "mt042001"),
                ("oa001001", "sk_oa001001"),
            ):
                (actors / asset / "mesh").mkdir(parents=True)
                (actors / asset / "mesh" / f"{bundle}.assetbundle").write_bytes(b"")
            models = Models(Path(folder), Path(folder) / "cache", lambda *a: "")
            # A weapon variant may carry only its prefab (its mesh is a sibling's); a costume may not. An enemy
            # look may borrow its family's skeleton when the family has one. Props (oa) are not shown.
            expected = {
                "ch008001": True,
                "wp001002": True,
                "wp005528": True,
                "ch019051": False,
                "../wp001002": False,
                "cm001001": True,
                "mt002004": True,
                "mt042001": False,
                "oa001001": False,
            }
            assert {asset: models.has(asset) for asset in expected} == expected

    def test_mask_name(self):
        base = Path("/a/assetbundle")
        assert index.mask_name(base / "text/en/main/season01/2000_001.assetbundle", base) == "text)en)main)season01)2000_001"


class TestMovies:
    FILES = (
        "mm01010101", "mm01010101_en", "mm02010401_en", "mm02010601", "mm02010801_en", "mm02020401_en", "mm02020801_en",
        "mv102_en", "mv_prm001", "mv_prm007", "mv_prm010", "mv_prm050", "mv_prm099", "mv_prm102_en",
    )  # fmt: skip

    @pytest.fixture
    def archive(self, tmp_path):
        library = ((1, 1001, 1), (7, 1006, 2), (8, 1007, 2), (9, 1008, 2), (10, 1009, 2), (102, 100002, 101))
        titles = {1001: "So Begins the Journey", 1006: "Repair the Sun", 1007: "Repair the Moon", 1008: "Mom", 1009: "Dad", 100002: "Eve"}
        announced = {1: "A new area has opened.", 7: "New costumes have arrived.", 10: "Abyssal quests are here.", 102: "Rion returns."}
        master = {
            "m_movie": [{"MovieId": n, "AssetId": n} for n, _, _ in library],
            "m_library_movie": [
                {"LibraryMovieId": n, "MovieId": n, "TitleLibraryTextId": text, "LibraryMovieCategoryId": category, "SortOrder": n}
                for n, text, category in library
            ],
            "m_dokan": [{"DokanContentGroupId": n, "StartDatetime": 1640995200000 + n} for n in announced],
            "m_dokan_content_group": [{"DokanContentGroupId": n, "ContentIndex": 1, "MovieId": n, "DokanTextId": n} for n in announced],
            "m_dokan_text": [{"DokanTextId": n, "Text": text} for n, text in announced.items()],
        }
        with contextlib.closing(sqlite3.connect(tmp_path / "archive.db")) as db, db:
            db.executescript("""
                CREATE TABLE meta(key PRIMARY KEY, value);
                CREATE TABLE text(key PRIMARY KEY, value, folder);
                CREATE TABLE movie(name PRIMARY KEY, file, size);
                CREATE TABLE subtitle(movie, lang, seq, start, finish, text);
                INSERT INTO text VALUES ('character.name.1015', 'Akeha', 'character'), ('character.name.1007', 'Dimos', 'character'),
                    ('character.name.1009', 'Gayle', 'character'), ('costume.name.ch015002', 'Abstract Assassin', 'costume');
                -- Season 3's opening is only there under its second name, and has its English words in the picture.
                INSERT INTO movie VALUES ('mm03010101_en', 'mm03010105_en.mp4', 1048576), ('mm03010105_en', 'mm03010105_en.mp4', 1048576);
                INSERT INTO subtitle VALUES ('mm03010101', 'ja', 0, 1, 2, 'x'),
                    ('mm02010801', 'ja', 0, 6.9, 9.4, 'x'), ('mm02010801', 'en', 0, 5.8, 9.4, 'So <tell> me' || char(10, 10) || 'kiddo'),
                    ('mm02010801', 'en', 1, 3661.05, 3662, 'Dad');
            """)
            db.executemany("INSERT INTO meta VALUES (?, ?)", [("master:" + table, json.dumps(rows)) for table, rows in master.items()])
            db.executemany("INSERT INTO text VALUES (?, ?, 'library')", [(f"movie.title.name.{n}", text) for n, text in titles.items()])
            db.execute("INSERT INTO text VALUES ('quest.main.chapter_number.2.2.4', 'The Moon IV', 'quest')")
            db.executemany("INSERT INTO movie VALUES (?, ?, 1048576)", [(name, name + ".mp4") for name in self.FILES])
        (tmp_path / "Movie").mkdir()
        (tmp_path / "Movie/winaura.mp4").write_bytes(b"win")
        return Archive(tmp_path / "archive.db", tmp_path, AppMovies([tmp_path / "Movie"]))

    def test_library_titles_play_their_story_movies(self, archive):
        movies = {m["title"]: m for g in archive.movies() for m in g["items"]}
        titles = ("So Begins the Journey", "Repair the Sun", "Repair the Moon", "Mom", "Dad", "Eve")
        assert {title: movies[title]["file"] for title in titles} == {
            "So Begins the Journey": "mm01010101_en.mp4",
            "Repair the Sun": "mm02010401_en.mp4",
            "Repair the Moon": "mm02020401_en.mp4",
            "Mom": "mm02020801_en.mp4",
            "Dad": "mm02010801_en.mp4",
            "Eve": "mv102_en.mp4",
        }
        assert movies["Repair the Moon"]["when"] == "The Moon IV"

    def test_announcement_clips_are_filed_as_announcements_and_nothing_is_listed_twice(self, archive):
        groups = {g["name"]: g["items"] for g in archive.movies()}
        assert [m["file"] for m in groups["Announcements · 2022"]] == [
            "mv_prm001.mp4",
            "mv_prm007.mp4",
            "mv_prm010.mp4",
            "mv_prm102_en.mp4",
        ]
        files = [m["file"] for items in groups.values() for m in items]
        # Every movie once, in one cut: the plain mm01010101 gives way to its English one, and the
        # first release of a Season 2 scene (mm02010601) to the one the Library plays.
        listed = {name + ".mp4" for name in self.FILES} - {"mm01010101.mp4", "mm02010601.mp4"} | {"mm03010105_en.mp4", "winaura.mp4"}
        assert sorted(files) == sorted(listed)

    def test_a_clip_without_a_caption_is_named_after_who_is_in_it(self, archive):
        clips = {m["file"]: m for g in archive.movies() if g["name"] == "Other clips" for m in g["items"]}
        assert (clips["mv_prm050.mp4"]["title"], clips["mv_prm050.mp4"]["when"]) == ("Akeha · Dimos · Gayle", "Abstract Assassin")
        assert clips["mv_prm099.mp4"]["title"] == "Untitled clip 99"

    def test_subtitles_only_where_the_words_are_not_in_the_picture(self, archive):
        movies = {m["file"]: m for g in archive.movies() for m in g["items"]}
        assert [(s["lang"], s["movie"]) for s in movies["mm02010801_en.mp4"]["subtitles"]] == [("en", "mm02010801"), ("ja", "mm02010801")]
        assert movies["mm03010105_en.mp4"]["subtitles"] == []
        archive.game_language = "ja"
        assert [s["lang"] for s in archive.movie_subtitles("mm03010101")] == ["ja"]

    def test_subtitle_track(self, archive):
        assert archive.subtitle_track("mm02010801", "en") == (
            "WEBVTT\n\n00:00:05.800 --> 00:00:09.400\nSo &lt;tell&gt; me\nkiddo\n\n01:01:01.050 --> 01:01:02.000\nDad\n"
        )
        assert archive.subtitle_track("mm02010801", "ko") == ""

    def test_movie_path_stays_with_the_movies(self, archive, tmp_path):
        (tmp_path / "resources").mkdir()
        for name in ("resources/a.mp4", "resources/a.txt", "secret.mp4"):
            (tmp_path / name).write_bytes(b"x")
        assert archive.movie_path("a.mp4") == (tmp_path / "resources/a.mp4").resolve()
        assert archive.movie_path("winaura.mp4") == tmp_path / "Movie/winaura.mp4"
        assert [archive.movie_path(n) for n in ("a.txt", "../secret.mp4", "b.mp4")] == [None] * 3

    def test_app_movies_come_out_of_the_apk_when_played(self, tmp_path):
        with zipfile.ZipFile(tmp_path / "base.apk", "w") as app:
            app.writestr("assets/Movie/winaura.mp4", b"win")
            app.writestr("assets/Movie/other.mp4", b"other")
        (tmp_path / "notices").mkdir()
        (tmp_path / "notices/source.txt").write_text(f"{tmp_path / 'base.apk'}\nassets/notices/\n", "utf-8")
        found = app_movies.find(tmp_path, tmp_path / "archive")
        assert found.files() == {"winaura.mp4": 3}
        assert not (tmp_path / "archive").exists()
        assert found.path("winaura.mp4").read_bytes() == b"win"
        assert found.path("other.mp4") is None and found.path("../base.apk") is None and found.path("picturebook_default.mp4") is None
        # An iPhone's file names its notices instead, and a server has neither.
        (tmp_path / "notices/source.txt").write_text("notices.zip\n", "utf-8")
        assert app_movies.find(tmp_path, tmp_path / "archive").files() == {} == app_movies.find(tmp_path / "none", tmp_path).files()

    def test_every_name_in_the_games_list_finds_its_content(self, tmp_path):
        def field(number, value):
            return bytes([number << 3 | 2, len(value)]) + value

        names = {"mm03010101_en": "a", "mm03010105_en": "a", "mm03010101": "b", "gone": "c"}
        rows = [field(4, field(3, name.encode() + b".mp4") + field(10, letter.encode() * 32)) for name, letter in names.items()]
        (tmp_path / "resources").mkdir()
        for name in ("mm03010105_en", "mm03010101", "unlisted"):
            (tmp_path / "resources" / (name + ".mp4")).write_bytes(b"1234")
        on_disk = [(name, name + ".mp4", 4) for name in ("mm03010101", "mm03010105_en", "unlisted")]
        assert index.movie_rows(tmp_path) == on_disk  # no list: the files as they are
        (tmp_path / "list.bin").write_bytes(b"".join(rows))
        assert index.movie_rows(tmp_path) == sorted([*on_disk, ("mm03010101_en", "mm03010105_en.mp4", 4)])
        (tmp_path / "list.bin").write_bytes(b"\x22\xff")
        assert index.movie_rows(tmp_path) == on_disk

    @pytest.mark.parametrize("name", [b"mm02010801", b"mm02010601", b"mm02010801_en"])
    def test_read_subtitles(self, monkeypatch, tmp_path, name):
        def text(value):
            return struct.pack("<I", len(value)) + value + b"\0" * (-len(value) % 4)

        cues = [(5.8, 9.4, "So tell me, kiddo..."), (12.1, 14.15, "陽那")]
        stream = text(b"text)en)mv)main)mm02010801") + text(name) + struct.pack("<I", len(cues))
        stream += b"".join(struct.pack("<ff", a, b) + text(words.encode()) for a, b, words in cues) + text(b"text)en)mv)main)mm02010801")
        bundle = tmp_path / "text/en/mv/main/mm02010801.assetbundle"
        bundle.parent.mkdir(parents=True)
        bundle.write_bytes(b"")
        monkeypatch.setattr(index.extract_names, "decrypt_text_bundle", lambda raw, mask: raw)
        monkeypatch.setattr(index.extract_names, "extract_bundle_streams", lambda raw: [stream])
        assert index.read_subtitles(bundle, tmp_path) == cues

    def test_library_pictures_go_with_library_movies_only(self, archive):
        art = {f"movie{n:03d}": f"picture {n}" for n in (1, 7, 8, 9, 10, 102)}
        assert collection(archive, "movies", "Movies", art, lambda assets: set())["pictures"] == {
            "mm01010101_en.mp4": "picture 1",
            "mm02010401_en.mp4": "picture 7",
            "mm02020401_en.mp4": "picture 8",
            "mm02020801_en.mp4": "picture 9",
            "mm02010801_en.mp4": "picture 10",
            "mv102_en.mp4": "picture 102",
        }

    def test_every_library_movie_has_its_own_file(self):
        bases = list(Archive.LIBRARY_MOVIES.values())
        assert len(set(bases)) == len(bases) == 22
        assert all(re.fullmatch(r"mm0[1-3]\d{6}", base) for base in bases)
        assert not set(bases) & set(Archive.REPEATED_MOVIES)


class TestInfoIcon:
    """Explanations sit behind an "i" (templates/_info.html): a details.info that opens without script."""

    @pytest.fixture(autouse=True)
    def _reset_bunker_text(self):
        yield
        bunker_text.use(None)

    @pytest.fixture
    def render(self):
        def render(name, **values):
            env = jinja2.Environment(
                loader=jinja2.FileSystemLoader(str(ROOT / "app/archive/templates")),
                autoescape=True,
                undefined=jinja2.StrictUndefined,
            )
            env.filters.update(rich=rich, prose=prose, plain=plain, quoted=quoted)
            env.globals.update(
                count=lambda n, word: f"{n} {word}{'' if n == 1 else 's'}",
                sections=[],
                images=False,
                sounds=False,
                asset=lambda path: path,
                pod_css="",
                img=lambda size, path: path,
                snd=lambda path: path,
                has_model=lambda asset: False,
            )
            bunker_text.install(env)
            return env.get_template(name).render(active="", theme="", **values)

        return render

    def test_undated_summon_explains_its_dates_behind_an_icon(self, render):
        when = {"label": "No date", "ran": False}
        item = {
            "id": 45,
            "title": "Mock Summons",
            "hero": "",
            "exchange": False,
            "english": False,
            "runs": [{"banner": 1, **when}],
            "medal": None,
            "shops": [],
        }
        html = render("schedule_summon.html", item=item, tabs={}, tab="summons")
        assert re.search(
            '<h3 class="has-info">Dates <details class="info"><summary aria-label="More information">i</summary>'
            "<div>No date in the game data\\. No English art, so it probably never ran globally\\.</div></details></h3>",
            html,
        )

    def test_counts_on_pages_take_singular_and_plural(self, render):
        for n, pity, _matches in ((1, "pity after 1 pull", "First 1 match."), (200, "pity after 200 pulls", "First 200 matches.")):
            item = {
                "id": 45,
                "title": "Mock Summons",
                "hero": "",
                "exchange": False,
                "english": True,
                "runs": [],
                "medal": {"shard": "Shard", "ceiling": n, "converts": ""},
                "shops": [],
            }
            assert pity + "</p>" in render("schedule_summon.html", item=item, tabs={}, tab="summons")
        assert [bunker_text.t_count("archive.search.first_matches", n) for n in (1, 60)] == ["First 1 match.", "First 60 matches."]
        html = render("music.html", groups=[])
        # The dialog's heading, by count: every form reaches the script.
        assert '"places": {"one": "Track {track} \\u00b7 {n} place", "other": "Track {track} \\u00b7 {n} places"}' in html

    def test_pages_follow_the_languages_plural_forms(self, render):
        polish = {
            f"archive.music.places_heading.{c}": f"Utwór {{track}} · {{n}} {w}"
            for c, w in (("one", "miejsce"), ("few", "miejsca"), ("many", "miejsc"), ("other", "miejsca"))
        }
        polish.update(
            {
                f"archive.schedule.away_days.{c}": f"{{n}} {w}"
                for c, w in (("one", "dzień"), ("few", "dni"), ("many", "dni"), ("other", "dnia"))
            }
        )
        polish.update(
            {
                f"archive.schedule.reward_days.{c}": f"{{n}} {w} nagród"
                for c, w in (("one", "dzień"), ("few", "dni"), ("many", "dni"), ("other", "dnia"))
            }
        )
        polish["archive.schedule.away"] = "Nieobecność {away}: {rewards}"
        bunker_text.use(polish, language="pl")
        html = render("music.html", groups=[])
        assert '<html lang="pl"' in html
        assert 'new Intl.PluralRules("pl")' in html
        for word in ("miejsce", "miejsca", "miejsc"):
            assert f'{{n}} {word}"' in html
        # Counted words the Schedule keeps are counted when read, in the language read in: 5 is "many" in Polish.
        stored = away(5, 2)
        assert said(stored) == "Nieobecność 5 dni: 2 dni nagród"
        bunker_text.use(None)
        assert said(stored) == "Away 5 days: 2 days of rewards"

    def test_numbers_the_schedule_keeps_are_written_in_the_language_read_in(self, render):
        stored = Schedule.price(None, {"PriceType": 2, "Price": 1200})
        assert said(stored) == "1,200 gems"
        bunker_text.use(
            {"archive.schedule.price_gems.one": "{count} Juwel", "archive.schedule.price_gems.other": "{count} Juwelen"}, language="de"
        )
        assert said(stored) == "1.200 Juwelen"

    def test_numbers_on_pages_are_written_in_the_pages_language(self, render):
        bunker_text.use({"x": "y"}, language="fr")
        gets = [{"name": "Gold", "count": 25000, "link": "", "enhanced": False}]
        item = {
            "name": "Shop",
            "kind": "",
            "when": {"label": ""},
            "items": [{"name": "Box", "price": "", "term": "", "limit": 0, "step": 1, "gets": gets}],
        }
        html = render("schedule_shop.html", item=item, tabs={}, tab="shops")
        assert "×25\u202f000" in html

    def test_schedule_note_is_behind_an_icon(self, render):
        for original, note in (
            (True, "Dates from the live service, in UTC."),
            (False, "Open Pod Programs once to see the original dates."),
        ):
            html = render("schedule.html", tab="other", tabs=[("other", "Other")], groups=[], original=original)
            assert '<h1 class="has-info">Schedule <details class="info">' in html
            assert note + "</div></details></h1>" in html
            assert ("Dates may include Pod Programs changes." in html) == (not original)

    def test_info_takes_markup_from_a_call_block(self):
        env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(ROOT / "app/archive/templates")), autoescape=True)
        bunker_text.install(env)
        html = env.from_string('{% from "_info.html" import info %}{% call info() %}<b>{{ x }}</b>{% endcall %}|{{ info(x) }}').render(
            x="<&>"
        )
        assert (
            html == '<details class="info"><summary aria-label="More information">i</summary><div><b>&lt;&amp;&gt;</b></div></details>|'
            '<details class="info"><summary aria-label="More information">i</summary><div>&lt;&amp;&gt;</div></details>'
        )


@pytest.mark.skipif(not (os.environ.get("ARCHIVE_DUMP") and os.environ.get("ARCHIVE_MASTER")), reason="set ARCHIVE_DUMP and ARCHIVE_MASTER")
class TestRealDump:
    @pytest.mark.skipif(not os.environ.get("BUNKER_TEST_JP_MASTER"), reason="needs JP master")
    def test_jp_record_posters_reach_timeline_and_detail_pages(self, tmp_path):
        revision = Path(os.environ["ARCHIVE_DUMP"])
        master = Path(os.environ["BUNKER_TEST_JP_MASTER"])
        index.build(revision, master, tmp_path / "archive.db")
        expected = {2000503: 518, 503: 518, 508: 529, 513: 533}
        # Only exercise replacements missing from this dump. Original art wins.
        missing = {
            key: event_campaign(banner)
            for key, banner in expected.items()
            if not any((revision / "assetbundle" / path).is_file() for path in art_variants(*event_bundles(banner)))
        }
        if not missing:
            pytest.skip("JP originals installed")
        app = create_app(revision, master, tmp_path, ROOT / "overlays/python/web/static")
        with TestClient(app) as client:
            timeline = client.get("/schedule?tab=timeline").text
            assert "/media/image/thumb/__asset__" in timeline
            rows = json.loads(re.search(r'id="ad-schedule">(.+?)</script>', timeline, re.DOTALL)[1])["rows"]
            for key, png in missing.items():
                link = f"/schedule/event/{key}"
                assert [row["art"] for row in rows if row["href"] == link] == [png.name]
                assert f"/media/image/view/{png.name}" in client.get(link).text
                assert f"/media/image/full/{png.name}" in client.get(link + "?art=1").text
                assert client.get(f"/media/image/thumb/{png.name}").content == png.read_bytes()
            client.cookies.set("lunar_design", "old")
            classic = client.get("/schedule?tab=timeline").text
            for png in missing.values():
                assert f"/media/image/thumb/{png.name}" in classic

    def test_build_and_open_every_page(self):
        revision, master = Path(os.environ["ARCHIVE_DUMP"]), Path(os.environ["ARCHIVE_MASTER"])
        # ARCHIVE_SCENARIO: the JSON the Go library's ScenarioToJSON writes for eventmap/main.
        scenario_json = os.environ.get("ARCHIVE_SCENARIO")
        scenario = (lambda folder, target: shutil.copy(scenario_json, target) and "") if scenario_json else None
        with tempfile.TemporaryDirectory() as folder:
            summary = index.build(revision, master, Path(folder) / "archive.db", scenario=scenario)
            assert summary["failed"] == 0
            assert summary["lines"] > 20000
            assert index.is_current(Path(folder) / "archive.db", revision, master)
            # Optional page dependencies: only this dump-backed test needs FastAPI.
            client = TestClient(create_app(revision, master, Path(folder), ROOT / "overlays/python/web/static"))
            for path in (
                "/",
                "/story",
                "/story?tab=sub",
                "/story?tab=side",
                "/story?tab=recollections",
                "/story/main/1/1",
                "/scene/1",
                "/records",
                "/records?tab=reports",
                "/records?tab=archives",
                "/records?tab=debris",
                "/movies",
                "/search?q=cage",
                "/characters",
                "/characters/1008",
                "/costume/ch008001",
                "/gallery",
                "/gallery?tab=events",
                "/gallery?tab=library",
                "/gallery?tab=photos",
                "/gallery/stills/season1",
                "/image?path=ui/still/season1/still_main_1100101.assetbundle",
                "/music",
                "/records?tab=memoirs",
                "/characters?tab=companions",
                "/characters?tab=cast",
                "/characters?tab=enemies",
                "/companion/cm001001",
                "/gallery/library/content",
                "/gallery/library/report",
                "/schedule",
                "/schedule?tab=summons",
                "/schedule?tab=events",
                "/schedule?tab=shops",
                "/schedule?tab=banners",
                "/schedule?tab=other",
                "/schedule/summon/45",
                "/schedule/event/500",
                "/schedule/event/1000510",
                "/schedule/event/2000510",
                "/schedule/event/1000317",
                "/schedule/event/317",
                "/schedule/shop/1007",
            ):
                assert client.get(path).status_code == 200, path
            # Whom the 3D viewer can stand beside a costume, and what each can do there.
            with tempfile.TemporaryDirectory() as other:
                shutil.copy(Path(folder) / "archive.db", other)
                viewer = TestClient(
                    create_app(
                        revision, master, Path(other), ROOT / "overlays/python/web/static", model=lambda *a: "", motion=lambda *a: ""
                    )
                )
                people = {row["asset"]: row for row in viewer.get("/viewer/company").json()}
                assert len(people) > 250
                moves = viewer.get(people["ch008001"]["motions"]).json()
                assert sum(m["idle"] for group in moves["motions"] for m in group["items"]) == 1
                assert [face["key"] for face in moves["faces"]] == ["face", "eyes", "mouth"]
                assert len(viewer.get(people["ch008001"]["weapons"]).json()["rows"]) > 600
                assert viewer.get("/viewer/ch999999/motions").status_code == 404
            assert client.get("/media/movie/../list.bin").status_code == 404
            assert client.get("/media/image/thumb/../list.bin").status_code == 404
            assert summary["costumes"] > 250
            assert summary["images"] > 1000
            assert summary["voiced"] > 20000
            assert summary["tracks"] > 300
            archive = Archive(Path(folder) / "archive.db", revision)
            # bgm_delay_settings is timing data, not a track.
            assert all(t["track"].isdigit() for g in archive.music() for t in g["tracks"])
            # Schedule: launch summons with their shards and exchange, named weapons, and dated events.
            plan = archive.schedule()
            automata = plan.find("summons", 45)
            assert (automata["title"], automata["runs"][0]["label"]) == (
                "NieR:Automata Crossover Summons Vol. 1",
                "28 Jul 2021 – 8 Sep 2021",
            )
            assert automata["medal"]["shard"] == "Shard (Automata Crossover)"
            gets = [g["name"] for x in automata["shops"][0]["items"] for g in x["gets"]]
            assert "Mock Type-4O Sword" in gets
            assert not ([g for g in gets if g.startswith("Weapon ")])
            assert plan.find("events", 500)["title"] == "Record: The Cage of Reincarnation"
            assert [plan.find("events", i)["shop"] for i in (1000510, 2000510, 510)] == [6008, 6020, 6064]
            assert [b["ticket"] for b in plan.find("events", 317)["boxes"]] == [6042, 6043, 6044]
            assert [b["ticket"] for b in plan.find("events", 1000317)["boxes"]] == [6029, 6030, 6031] * 2
            assert plan.find("events", 1000317)["boxes"][0]["name"] == "Parrah-Noya Bronze Summons Ticket"
            assert plan.timeline()[0]["label"] == "July 2021"
            # Rows parked at a 2099 placeholder are undated, not "never ran"; a shard exchange dates them as on the server.
            assert plan.find("summons", 159)["runs"][0]["label"] == "10 May 2022 – 13 Jun 2022"
            undated = next(g for g in plan.summons() if g["key"] == "never")
            assert undated["label"] == "No date in the game data"
            assert 60 in [s["id"] for s in undated["items"]]  # Paid Only: Water-Elemental Summons
            assert plan.find("summons", 60)["english"]
            # Weapons carry their art; the game's two "Defective" versions are listed too.
            weapons = {w["name"]: w for w in archive.weapons()}
            assert len(weapons) > 600
            assert weapons["Defective Akagi"]["asset"] == "wp001516"
            assert weapons["Akagi"]["art"].endswith("wp001516_full.assetbundle")
            # Names come from the lowest evolution step a weapon has (wp001043.5), and none is left as an id.
            assert "Hamelin Prototype Sword II" in weapons
            assert not ([n for n in weapons if n.startswith("wp")])
            # Movies: the seasons' cutscenes and story scenes, the title screen, then announcements by year.
            movies = {g["name"]: g["items"] for g in archive.movies()}
            assert list(movies)[:4] == ["Season 1 · Girl", "Season 2 · Sun/Moon", "Season 3 · People/World", "Title screen"]
            # A Library cutscene plays its story movie and names its chapter; the other story scenes follow.
            cutscenes = {m["title"]: m for m in movies["Season 2 · Sun/Moon"]}
            assert cutscenes["I'll Repair the Moon, and Then..."]["file"].startswith("mm02020401")
            assert cutscenes["I'll Repair the Moon, and Then..."]["when"] == "The Moon III: Daybreak"
            assert cutscenes["I want to... my dad."]["file"].startswith("mm02010801")
            assert [s["lang"] for s in cutscenes["I want to... my dad."]["subtitles"]] == ["en", "ja", "ko"]
            # Scenes released twice are listed once, and Season 3's openings in English, not Japanese.
            assert not [m for m in cutscenes.values() if m["file"].startswith(("mm020106", "mm020206"))]
            opening = next(m for m in movies["Season 3 · People/World"] if m["title"] == "Hello, Everyone")
            assert (opening["file"], opening["subtitles"]) == ("mm03010105_en.mp4", [])
            assert client.get("/media/subtitles/mm02010801/en.vtt").text.startswith("WEBVTT")
            assert not [m for items in movies.values() for m in items if m["title"].startswith("Untitled clip")]
            files = [m["file"] for items in movies.values() for m in items]
            assert len(files) == len(set(files))
            assert "2022" in " ".join(movies)
            assert not ([m for items in movies.values() for m in items if re.fullmatch("m[mv]\\w*\\d+", m["title"])])
            # Season 1's chapter 8 scene plays its English-voice cut.
            assert any(m["file"] == "mm01010801_envoice_entext.mp4" for m in movies["Season 1 · Girl"])
            # Music: filed where each track is first heard, with the other places; silence is not a track.
            music = {g["name"]: g["tracks"] for g in archive.music()}
            if scenario:
                assert list(music)[:3] == ["Season 1 · Girl", "Season 2 · Sun/Moon", "Season 3 · People/World"]
                assert "Battle" in music
                hina = next(t for t in music["Season 2 · Sun/Moon"] if t["track"] == "1071")
                assert hina["places"][0] == "The Sun: Prologue"
            assert "9999" not in {t["track"] for tracks in music.values() for t in tracks}
            # A costume without full art shows its large card.
            assert archive.costume("ch051001")["full"].endswith("ch051001_large.assetbundle")
            # Each costume lists its own signature moves only, and no two motions share a name.
            motions = archive.motions("ch008001")
            assert not (any("ch008004" in m["clip"] for m in motions))
            assert len({(m["group"], m["label"]) for m in motions}) == len(motions)
            if scenario:
                # Chapters carry the game's names, and main-story lines their speakers.
                seasons = {s["season"]: s for s in archive.main_chapters()}
                assert seasons[2]["chapters"][0]["number"] == "The Sun: Prologue"
                assert "Chapter" not in " ".join(c["number"] for s in seasons.values() for c in s["chapters"])
                assert summary["speakers"] > 5000
                first = archive.scene(
                    next(s for s in archive.scenes(area="main", season=2, chapter=102) if s["name"] == "MID_b010_0020g")["id"]
                )
                narration = archive.scene(archive.scenes(area="main", season=2, chapter=102)[0]["id"])
                assert not (any(line["speaker"] for line in narration["lines"]))
                assert "Hina" in {line["speaker"] for line in first["lines"]}
                # Stories outside the main one carry their character's or event's name.
                assert archive.group_title("eid", "a02020") == "Rion"
                assert archive.group_title("vid", "001020").startswith("Record:")
                assert all(g["title"] for k in ("eid", "lid", "cid", "vid", "sid") for g in archive.sub_groups(k))
                # The Library: every summary filed under a named chapter, event or character.
                library = {s["name"]: s for s in archive.recollections()}
                assert len(library) == 7
                assert sum(len(h["items"]) for s in library.values() for h in s["headings"]) == 535
                assert all(h["name"] for s in library.values() for h in s["headings"])
                assert [h["name"] for h in library["Character Quests"]["headings"]][:2] == ["Rion", "Gayle"]
            # Gallery pictures carry names: stills by chapter, Library art by what it goes with.
            stills = archive.gallery_images("stills", "season1")
            assert stills[0]["items"][0]["title"] == "Still 1"
            assert not ([i for g in stills for i in g["items"] if "still_main" in g["name"]])
            reports = {g["name"]: g["items"] for g in archive.gallery_images("library", "report")}
            assert all(i["title"] for items in reports.values() for i in items)
            assert archive.group_label("library", "content") == "Dark Memories"
            # Companions, Memoirs and Debris with their art; the other models named where the game names them.
            companions = archive.companions()
            assert len(companions) == 53
            assert all(c["full"] for c in companions)
            memoirs = archive.memoirs()
            assert sum(len(g["items"]) for g in memoirs) > 100
            assert all(i["art"] for g in memoirs for i in g["items"])
            assert sum(1 for d in archive.debris() if d["art"]) > 150
            cast = {f["family"]: f for f in archive.model_families("cast")}
            assert cast["ma001"]["name"] == "Mama"
            enemies = {f["family"]: f for f in archive.model_families("enemies")}
            # The game's own model names first (costume.name.mt…), then boss names.
            assert enemies["mt008"]["name"] == "Multi-limb Type"
            assert enemies["mt002"]["name"] == "Puppet Type"
            assert "Kimono Puppet" in {m["label"] for m in enemies["mt002"]["models"]}
            assert not ([f for f in enemies.values() if "■" in f["name"]])
            assert sum(f["section"] == "Unnamed" for f in enemies.values()) <= 2
            if scenario:
                assert archive.group_label("events", "001010").startswith("Record:")
                assert sum(1 for s in archive.recollections() for h in s["headings"] for i in h["items"] if i["art"]) > 300
            assert client.get("/media/audio/../list.bin").status_code == 404
            # The 3D viewer's glTF loader fetches embedded textures from blob: URLs.
            policy = client.get("/").headers["content-security-policy"]
            assert "connect-src 'self' blob:" in policy
            assert "img-src 'self' data: blob:" in policy
