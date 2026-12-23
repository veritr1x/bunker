#!/usr/bin/env python3
"""The Archive: scene ordering, text cleanup, safe markup, and (with a dump) a full index build.

The parsing tests need nothing but the repository. Set ARCHIVE_DUMP to an
extracted revisions/0 folder and ARCHIVE_MASTER to 20240404193219.bin.e to also
build the index from real game files and open every page. Needs lz4,
pycryptodome and msgpack; the page test also needs fastapi and jinja2.
"""
from pathlib import Path
import os, re, shutil, sqlite3, sys, tempfile, unittest

root = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(root / "android/app/src/main/python"), str(root / "upstream/lunar-base/tools")]
from archive import index  # noqa: E402
from archive.content import plain, prose, rich  # noqa: E402


class StoryPack(unittest.TestCase):
    def test_switch_live_pack_on_existing_index(self):
        import bunker_text
        import json
        from archive.content import Archive
        from archive.search_index import build_search_index
        self.addCleanup(bunker_text.use, None)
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
                db.executemany("INSERT INTO line VALUES (1, ?, ?, 'voice', ?, 'Mama')",
                               [(1, "Stone towers above", key), (2, "Try speaking", choice),
                                (3, "Regional fallback", "absent"), (4, "Keep me", "invalid")])
                build_search_index(db)
            db.close()
            archive = Archive(catalogue, root)
            original = catalogue.read_bytes()
            self.assertEqual(archive._record_texts("weapon.story."), {"weapon.story.1": "Original story"})
            for pack in ({"game": {key: "Tours de pierre", key.lower(): "wrong case",
                                    choice: r"Essayer\nde parler:<TAP>", "invalid": "bad\nvalue",
                                    "weapon.story.1": "Une pierre"}},
                         {"language": "fr", "bunker": {"common.close": "Fermer"}, "game": {
                             key: "Tours de pierre", choice: "Essayer<br>de parler", "invalid": "",
                             "weapon.story.1": "Une pierre"}}):
                active.write_text(json.dumps(pack), encoding="utf-8")
                bunker_text.reload(active)
                scene = archive.scene(1)
                self.assertEqual([row["text"] for row in scene["lines"]],
                                 ["Tours de pierre", "Essayer\nde parler", "Regional fallback", "Keep me"])
                self.assertEqual((scene["lines"][0]["voice"], scene["lines"][0]["speaker"]), ("voice", "Mama"))
                self.assertEqual(archive.scenes(area="main")[0]["preview"], "Tours de pierre")
                self.assertEqual(archive.sub_groups("main")[0]["preview"], "Tours de pierre")
                self.assertEqual(archive._record_texts("weapon.story.")["weapon.story.1"], "Une pierre")
                self.assertEqual(archive.search("pierre")["lines"][0]["text"], "Tours de pierre")
                self.assertEqual(archive.search("pierre")["records"][0]["value"], "Une pierre")
                self.assertFalse(archive.search("Stone")["lines"])
            active.unlink()
            bunker_text.reload(active)
            self.assertEqual(archive.scene(1)["lines"][0]["text"], "Stone towers above")
            self.assertEqual(archive.search("Stone")["lines"][0]["text"], "Stone towers above")
            self.assertEqual(archive._record_texts("weapon.story.")["weapon.story.1"], "Original story")
            self.assertEqual(catalogue.read_bytes(), original)


class LocalText(unittest.TestCase):
    """Japanese and Korean names, for pages shown in the game's language."""

    def test_indexes_names_but_not_story_lines(self):
        with tempfile.TemporaryDirectory() as folder:
            assetbundle = Path(folder)
            for lang, area in (("ja", "possession"), ("ko", "mission"), ("ja", "main"), ("ru", "possession")):
                (assetbundle / "text" / lang / area).mkdir(parents=True, exist_ok=True)
                (assetbundle / "text" / lang / area / "a.assetbundle").write_bytes(b"")
            (assetbundle / "text/ja/possession/._a.assetbundle").write_bytes(b"")  # macOS copy junk
            words = {"ja/possession": "// header\nconsumable_item.name.117004:1202110\u671fx\n",
                     "ko/mission": "mission.name.1:\uc218\ub77d\n",
                     "ja/main": "story.line.1:\u3042\n"}

            def read(bundle, root):
                if bundle.name.startswith("._"):
                    raise ValueError("not a bundle")
                return [("a", words[bundle.parent.relative_to(root / "text").as_posix()])]

            db = sqlite3.connect(":memory:")
            db.execute("CREATE TABLE text_local(lang TEXT, key TEXT, value TEXT, PRIMARY KEY(lang, key))")
            index.index_local_text(db, assetbundle, read=read)
            self.assertEqual(sorted(db.execute("SELECT lang, key, value FROM text_local")),
                             [("ja", "consumable_item.name.117004", "1202110\u671fx"), ("ko", "mission.name.1", "\uc218\ub77d")])


class Parsing(unittest.TestCase):
    def test_schedule_dates(self):
        from archive.schedule import span
        self.assertEqual(span(1627509600000, 1631066399000)["label"], "28 Jul 2021 – 8 Sep 2021")
        self.assertEqual(span(1598925600000, 1630375199000)["label"], "Launch – 31 Aug 2021")  # began before global launch
        self.assertEqual(span(90000000, 253370854800000)["label"], "From launch, no end")
        self.assertFalse(span(2217758400000, 2218881599000)["ran"])  # a placeholder date after the service


    def test_schedule_counts_take_singular_and_plural(self):
        from archive.schedule import LAUNCH, Schedule
        from archive.words import resolve
        DAY = 86400000
        for n, words in ((1, ("1 gem", "Away 1 day: 1 day of rewards")), (30, ("30 gems", "Away 30 days: 30 days of rewards"))):
            tables = {"m_comeback_campaign": [{"ComebackCampaignId": 1, "ComebackJudgeDayCount": n, "GrantCampaignTermDayCount": n,
                                               "ComebackJudgeStartDatetime": LAUNCH + DAY, "ComebackJudgeEndDatetime": LAUNCH + 2 * DAY}]}
            s = Schedule(lambda table: tables.get(table, []), lambda prefix: {}, lambda path: False)
            comeback = next(x for x in s.other() if x["key"] == "comeback")
            self.assertEqual((resolve(s.price({"PriceType": 2, "Price": n})), resolve(comeback["items"][0]["title"])), words)

    def test_chapter_titles_follow_the_text_id_across_regions(self):
        from archive.schedule import Schedule
        chapters = [dict(EventQuestChapterId=i, NameEventQuestTextId=993, BannerAssetId=0,
                         EventQuestSequenceGroupId=0, StartDatetime=1, EndDatetime=2,
                         EventQuestType=1, DisplaySortOrder=1) for i in range(400014, 400018)]
        texts = {"quest.event.chapter_title.400015": "Crossover Commemoration Once Per Day Quest"}
        for label in ("Golden Week Challenge Quest", "ゴールデンウィークチャレンジクエスト"):
            if label != "Golden Week Challenge Quest":
                texts["quest.event.chapter_title.993"] = label
            schedule = Schedule(lambda name: chapters if name == "m_event_quest_chapter" else [],
                                lambda prefix: texts, lambda path: False)
            self.assertEqual([item["title"] for group in schedule.events() for item in group["items"]],
                             [label] * 4)

    def test_event_images_are_scoped_to_their_campaigns(self):
        from archive.regions import event_campaign
        from archive.schedule import Schedule
        chapters = [dict(EventQuestChapterId=i, NameEventQuestTextId=400003,
                         BannerAssetId=91101 + i - 400003 if i < 400010 else 930,
                         EventQuestSequenceGroupId=0, StartDatetime=1, EndDatetime=2,
                         EventQuestType=9, DisplaySortOrder=1) for i in range(400003, 400011)]
        native = "ui/quest/ja/banner/event_banner_91103.assetbundle"
        schedule = Schedule(lambda name: chapters if name == "m_event_quest_chapter" else [],
                            lambda prefix: {}, lambda path: path == native)
        events = {row["id"]: row["art"] for group in schedule.events() for row in group["items"]}
        for ident in range(400003, 400010):
            self.assertEqual(events[ident], native if ident == 400005 else f"event_banner_{91101 + ident - 400003}.png")
        self.assertEqual(events[400010], event_campaign(930).name)
        # A native door alone should never replace the portrait.
        poster = "ui/quest/ja/banner/event_banner_930.assetbundle"
        door = "ui/quest/ja/mom_banner/event_mom_banner_930.assetbundle"
        for files, expected in [({door}, event_campaign(930).name), ({poster, door}, poster)]:
            schedule = Schedule(lambda name: chapters if name == "m_event_quest_chapter" else [],
                                lambda prefix: {}, files.__contains__)
            self.assertEqual(schedule.find("events", 400010)["art"], expected)

    def test_campaign_home_banner_uses_the_door_strip(self):
        from archive.schedule import Schedule
        home = dict(MomBannerId=79, DestinationDomainType=23, DestinationDomainId=259,
                    BannerAssetName="event_mom_banner_930", StartDatetime=1628175600000, EndDatetime=1629298799000)
        for banner in (930, 91101):
            asset = home["BannerAssetName"] = f"event_mom_banner_{banner}"
            local = f"ui/mom_banner/ja/mom_banner_{asset}.assetbundle"
            door = f"ui/quest/ja/mom_banner/{asset}.assetbundle"
            for files, expected in [(set(), asset + ".png"), ({door}, door), ({local, door}, local)]:
                schedule = Schedule(lambda name: [home] if name == "m_mom_banner" else [],
                                    lambda prefix: {}, files.__contains__)
                self.assertEqual(schedule.find("banners", 79)["art"], expected)

    def test_summon_titles_fix_the_game_text(self):
        from archive.schedule import Schedule
        texts = {"gacha.title.limited_416": "Paid Only: Abstract Ruler Summons", "gacha.title.limited_418": "Automata Cameo Celebration Festival Summons"}
        s = Schedule(lambda table: [], lambda prefix: {k: v for k, v in texts.items() if k.startswith(prefix)}, lambda path: False)
        self.assertEqual(s.summon_title(416, "limited_416"), "Abstract Ruler Summons")  # the game text swaps 416 and 417
        self.assertEqual(s.summon_title(581001, "step_up_581001"), "Paid Only: Mechanical Hunter Multi-Step Summons")  # Japanese only
        self.assertEqual(s.summon_title(418, "limited_418"), "Automata Cameo Celebration Festival Summons")

    def test_main_scenes_by_season_chapter_and_scene(self):
        self.assertEqual(index.describe_scene("main", "main/season01", "MID_a120_3060g"),
                         {"kind": "mid", "season": 1, "chapter": 12, "group": "a120", "sort": 30600})
        pid = index.describe_scene("main", "main/season01", "PID_a120_3060g")
        self.assertEqual((pid["chapter"], pid["sort"]), (12, 30601))  # right after the matching MID scene
        self.assertEqual(index.describe_scene("main", "main/season02", "2201_003")["chapter"], 1)

    def test_other_scenes_group_by_code(self):
        found = index.describe_scene("sub", "sub/season01", "EID_a01040_1010g")
        self.assertEqual((found["kind"], found["group"], found["season"]), ("eid", "a01040", 1))
        self.assertEqual(index.describe_scene("side", "side", "SID_0000_0010g")["group"], "0000")

    def test_lines_follow_their_numbers(self):
        keys = ["CID_a01040_1010g_00200_01040_1", "CID_a01040_1010g_00110_01040_1", "CID_a01040_1010g_00100_01040_1"]
        ordered = sorted(keys, key=lambda k: index.line_number(k, "CID_a01040_1010g"))
        self.assertEqual(ordered, keys[::-1])

    def test_clean_text(self):
        self.assertEqual(index.clean(r"\nWhere am I?\nWhy?:<TAP>"), "Where am I?\nWhy?")
        self.assertEqual(index.clean("Massive towers.<br><br>The Cage."), "Massive towers.\n\nThe Cage.")

    def test_markup_is_escaped_except_italics(self):
        self.assertEqual(rich("I <i>wasn't</i> human.\n<script>x</script> & <color=red>red</color>"),
                         "I <i>wasn't</i> human.<br>x &amp; red")

    def test_italics_never_leak(self):
        self.assertEqual(rich("<i>Tap. Tap."), "<i>Tap. Tap.</i>")
        self.assertEqual(rich("done</i> here"), "done here")

    def test_upper_case_italics_and_lone_brackets(self):
        self.assertEqual(rich("<I>Hush.</I> Hey Hina! <3"), "<i>Hush.</i> Hey Hina! &lt;3")
        self.assertEqual(rich("<i>charms.</I. As"), "<i>charms.</i>. As")  # a tag missing its ">"

    def test_story_lines_reflow_but_deliberate_breaks_stay(self):
        # The game breaks lines for its narrow text box; mid-sentence breaks join, so the text fills any screen.
        self.assertEqual(prose("A dark monster finds a sad girl in The Cage. Wanting to become\nhuman, he offers to eat her dreams—though he did not know\n<i>why</i> he wants to be human."),
                         "A dark monster finds a sad girl in The Cage. Wanting to become human, he offers to eat her dreams—though he did not know <i>why</i> he wants to be human.")
        self.assertEqual(prose("for a rumor had spread of  \ntreasure hiding so"), "for a rumor had spread of treasure hiding so")
        self.assertEqual(prose("■ [TOP SECRET] Capture and Destruction of\nYoRHa Units 8B, 22B, 64B\nSender: Commander"),
                         "■ [TOP SECRET] Capture and Destruction of YoRHa Units 8B, 22B, 64B<br>Sender: Commander")
        self.assertEqual(prose("A statue appears. The bird\n—which I thought was a statue—begins to flap."), "A statue appears. The bird —which I thought was a statue—begins to flap.")
        # A break after a sentence, before a symbol or a digit, and blank lines stay.
        self.assertEqual(prose("It is all right.\nShe smiles."), "It is all right.<br>She smiles.")
        self.assertEqual(prose("□ I am not a robot.\n↑ Click the box"), "□ I am not a robot.<br>↑ Click the box")
        self.assertEqual(prose("65726564206c6f6f6b73\n74696f6e20616e64"), "65726564206c6f6f6b73<br>74696f6e20616e64")
        self.assertEqual(prose("One.\n\nTwo"), "One.<br><br>Two")
        self.assertEqual(prose("Dear ■■■■■,\nThis year I want paint!"), "Dear ■■■■■,<br>This year I want paint!")  # a letter's greeting
        self.assertEqual(prose("■ PS: Regarding restrictions on access of said information\nSender: Commander"),
                         "■ PS: Regarding restrictions on access of said information<br>Sender: Commander")  # a header line
        self.assertEqual(prose("■Confidential Mission Details\nSender: Operator 6O"), "■Confidential Mission Details<br>Sender: Operator 6O")
        self.assertEqual(prose("I don't need to be an ■■■■■ so long as ■■■■■\nand ■■■■■ get ■■■■■."),
                         "I don't need to be an ■■■■■ so long as ■■■■■ and ■■■■■ get ■■■■■.")  # censored words, one sentence
        self.assertEqual(prose("in the end, scattered over the seas,\nAnd then"), "in the end, scattered over the seas, And then")

    def test_previews_are_plain_and_cut_at_a_word(self):
        self.assertEqual(plain("<align=center><i>There is someone\nI must see.</i>"), "There is someone I must see.")
        self.assertEqual(plain("Everybody knows them, but nobody knows them well.", 30), "Everybody knows them, but…")

    def test_chapters_follow_the_event_maps_that_play_them(self):
        maps = {"0201002001010c": [["MID_b010_0020g_00100_01060_1", 19008, 0]] * 3,
                "0202002001010c": [["MID_b110_0020g_00100_01060_1", 19008, 0]],
                "0201008011190c": [["MID_b080_0070_00400_01090_1", 0, 0]],  # an ending both routes play
                "0202008011190c": [["MID_b080_0070_00400_01090_1", 0, 0]],
                "0201003001010c": [["MID_a999_0010_00100_00040_0", 0, 0]],  # shared by many chapters
                "0201004001010c": [["MID_a999_0010_00100_00040_0", 0, 0]],
                "0202005001010c": [["MID_a999_0010_00100_00040_0", 0, 0]]}
        self.assertEqual(index.chapter_groups(maps), {"b010": 102, "b110": 202, "b080": 108})

    def test_speakers_from_event_maps_then_the_voice_code(self):
        maps = {"m": [["S_x_00100_01060_1", 19008, 0], ["S_x_00200_01080_1", 2, 61]]}
        lines = [("S_x_00100_01060_1", "S_x", "2"), ("S_x_00200_01080_1", "S_x", "2"),
                 ("S_x_00300_01060_1", "S_x", "2"),  # same voice in the same scene
                 ("S_y_00100_00050_0", "S_y", "2"),  # a system voice: never guessed
                 ("S_x_00100_01060_1", "2201_001", "2")]  # a key from another file: not this line's
        names = {19008: "Hina", 2: "Mama", 61: "Soldier"}
        self.assertEqual(index.line_speakers(lines, maps, names),
                         {"s_x_00100_01060_1": "Hina", "s_x_00200_01080_1": "Soldier", "s_x_00300_01060_1": "Hina"})

    def test_stories_take_their_character_or_event_names(self):
        maps = {"character/0000008001001p": {"paths": ["sub)season01)cid_a02020_1010g"]},
                "endcontents/0008004000001n": {"paths": ["sub)season01)eid_a02020_1010g"]},
                "marathon/0001020001001n": {"paths": ["sub)season01)vid_001020_1"]},
                "side/0001008000001s": {"paths": ["side)sid_0010_0010g", "side)sid_9999_0010g"]},
                "side/0001019000001s": {"paths": ["side)sid_0000_0010g", "side)sid_9999_0010g"]}}
        master = {"m_event_quest_chapter": [{"EventQuestChapterId": 901, "NameEventQuestTextId": 1, "EventQuestSequenceGroupId": 1},
                                            {"EventQuestChapterId": 501, "NameEventQuestTextId": 2, "EventQuestSequenceGroupId": 2}],
                  "m_event_quest_sequence_group": [{"EventQuestSequenceGroupId": 1, "EventQuestSequenceId": 1},
                                                   {"EventQuestSequenceGroupId": 2, "EventQuestSequenceId": 2}],
                  "m_event_quest_sequence": [{"EventQuestSequenceId": 1, "QuestId": 120001}, {"EventQuestSequenceId": 2, "QuestId": 200031}],
                  "m_quest_scene": [{"QuestId": 120001, "EventMapNumberUpper": 8}, {"QuestId": 200031, "EventMapNumberUpper": 1020}],
                  "m_event_quest_chapter_character": [{"EventQuestChapterId": 901, "CharacterId": 1008}]}
        texts = {"character.name.1008": "Rion", "character.name.1019": "Fio", "quest.event.chapter_title.2": "Record: Den of Madness"}
        self.assertEqual(index.story_titles(maps, master, texts),
                         {("cid", "a02020"): "Rion", ("eid", "a02020"): "Rion", ("lid", "a02020"): "Rion",
                          ("vid", "001020"): "Record: Den of Madness", ("sid", "0010"): "Rion", ("sid", "0000"): "Fio",
                          ("sid", "9999"): "Other scenes"})

    def test_library_files_summaries_like_the_game(self):
        texts = {"story.Main.Quest.0002.0016.0305": "S2", "mqt.305p1": "The Bond's Beginning",
                 "quest.main.chapter_number.2.1.2": "The Sun I: The Dawn", "quest.main.chapter_title.2.1.2": "Binding Magick",
                 "quest.event.chapter.story.01.0002.0001": "E", "quest.event.chapter_title.501": "Record: Den of Madness",
                 "quest.event.chapter.story.06.0001.0001": "C", "character.name.1008": "Rion",
                 "limit.content.story.0130003": "L", "character.name.1019": "Fio",
                 "content.story.0005003.000001": "D"}
        master = {"m_main_quest_chapter": [{"MainQuestChapterId": 16, "MainQuestRouteId": 2, "SortOrder": 2}],
                  "m_main_quest_route": [{"MainQuestRouteId": 2, "SortOrder": 1}],
                  "m_event_quest_chapter": [{"EventQuestChapterId": 501, "EventQuestType": 1, "SortOrder": 2, "NameEventQuestTextId": 501,
                                             "EventQuestSequenceGroupId": 0},
                                            {"EventQuestChapterId": 901, "EventQuestType": 6, "SortOrder": 1, "NameEventQuestTextId": 0,
                                             "EventQuestSequenceGroupId": 0},
                                            {"EventQuestChapterId": 500001, "EventQuestType": 11, "SortOrder": 1, "NameEventQuestTextId": 0,
                                             "EventQuestSequenceGroupId": 7}],
                  "m_event_quest_sequence_group": [{"EventQuestSequenceGroupId": 7, "EventQuestSequenceId": 7}],
                  "m_event_quest_sequence": [{"EventQuestSequenceId": 7, "QuestId": 130003}],
                  "m_event_quest_chapter_character": [{"EventQuestChapterId": 901, "CharacterId": 1008},
                                                      {"EventQuestChapterId": 500001, "CharacterId": 1019}]}
        maps = {"endcontents/0005003000001n": {"paths": ["sub)season01)eid_a01040_1010g"]}}
        got = {(section, heading, title, text) for section, heading, _, title, _, text, _ in index.library_entries(texts, master, maps)}
        self.assertEqual(got, {("Season 2", "The Sun I: The Dawn · Binding Magick", "The Bond's Beginning", "S2"),
                               ("Events", "Record: Den of Madness", "", "E"), ("Character Quests", "Rion", "", "C"),
                               ("Recollections of Dusk", "Fio", "", "L"), ("Dark Memories", "a01040", "", "D")})

    def test_3d_sets_only_convert_installed_allowlisted_folders(self):
        from archive.media import Models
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
            self.assertEqual(set(models.stages()), {"bg007001", "fd900002"})
            self.assertEqual(Models(root, root / "cache", None).stages(), [])
            self.assertFalse(models.has("bg007001"))
            for key in ("fd002003", "bg000000", "ch008001", "../bg007001"):
                with self.assertRaises(FileNotFoundError):
                    models.environment(key)
            first = models.environment("bg007001")
            self.assertEqual(first.read_bytes(), b"glTF")
            self.assertEqual(models.environment("bg007001"), first)
            self.assertEqual(called, [rooms / "bg007001"])
            # High detail asks for the same set beside it, in the folder the converter reads as full size.
            full = models.environment("bg007001", True)
            self.assertEqual((full.parent.name, full.name, full.parent.parent), ("full", first.name, first.parent))

    def test_models_cover_costumes_weapons_and_more(self):
        from archive.media import Models
        with tempfile.TemporaryDirectory() as folder:
            actors = Path(folder) / "3d" / "actor"
            for asset, bundle in (("ch008001", "sk_ch008001"), ("wp001002", "sk_wp001002"), ("wp005528", "wp005528"),
                                  ("ch019051", "ch019051"), ("cm001001", "sk_cm001001"), ("mt002001", "sk_mt002001"),
                                  ("mt002004", "mt002004"), ("mt042001", "mt042001"), ("oa001001", "sk_oa001001")):
                (actors / asset / "mesh").mkdir(parents=True)
                (actors / asset / "mesh" / f"{bundle}.assetbundle").write_bytes(b"")
            models = Models(Path(folder), Path(folder) / "cache", lambda *a: "")
            # A weapon variant may carry only its prefab (its mesh is a sibling's); a costume may not. An enemy
            # look may borrow its family's skeleton when the family has one. Props (oa) are not shown.
            self.assertEqual([models.has(a) for a in ("ch008001", "wp001002", "wp005528", "ch019051", "../wp001002", "cm001001",
                                                      "mt002004", "mt042001", "oa001001")],
                             [True, True, True, False, False, True, True, False, False])

    def test_mask_name(self):
        base = Path("/a/assetbundle")
        self.assertEqual(index.mask_name(base / "text/en/main/season01/2000_001.assetbundle", base), "text)en)main)season01)2000_001")


class InfoIcon(unittest.TestCase):
    """Explanations sit behind an "i" (templates/_info.html): a details.info that opens without script."""

    def render(self, name, **values):
        import jinja2
        from archive.content import quoted
        env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(root / "android/app/src/main/python/archive/templates")),
                                 autoescape=True, undefined=jinja2.StrictUndefined)
        env.filters.update(rich=rich, prose=prose, plain=plain, quoted=quoted)
        env.globals.update(count=lambda n, word: f"{n} {word}{'' if n == 1 else 's'}", sections=[], images=False, sounds=False,
                           asset=lambda path: path, pod_css="", img=lambda size, path: path, snd=lambda path: path,
                           has_model=lambda asset: False)
        import bunker_text
        bunker_text.install(env)
        return env.get_template(name).render(active="", theme="", **values)

    def test_undated_summon_explains_its_dates_behind_an_icon(self):
        when = {"label": "No date", "ran": False}
        item = {"id": 45, "title": "Mock Summons", "hero": "", "exchange": False, "english": False, "runs": [{"banner": 1, **when}],
                "medal": None, "shops": []}
        html = self.render("schedule_summon.html", item=item, tabs={}, tab="summons")
        self.assertRegex(html, r'<h3 class="has-info">Dates <details class="info"><summary aria-label="More information">i</summary>'
                               r'<div>No date in the game data\. No English art, so it probably never ran globally\.</div></details></h3>')

    def test_counts_on_pages_take_singular_and_plural(self):
        for n, pity, matches in ((1, "pity after 1 pull", "First 1 match."), (200, "pity after 200 pulls", "First 200 matches.")):
            item = {"id": 45, "title": "Mock Summons", "hero": "", "exchange": False, "english": True, "runs": [],
                    "medal": {"shard": "Shard", "ceiling": n, "converts": ""}, "shops": []}
            self.assertIn(pity + "</p>", self.render("schedule_summon.html", item=item, tabs={}, tab="summons"))
        import bunker_text
        self.assertEqual([bunker_text.t_count("archive.search.first_matches", n) for n in (1, 60)], ["First 1 match.", "First 60 matches."])
        html = self.render("music.html", groups=[])
        # The dialog's heading, by count: every form reaches the script.
        self.assertIn('"places": {"one": "Track {track} \\u00b7 {n} place", "other": "Track {track} \\u00b7 {n} places"}', html)

    def test_pages_follow_the_languages_plural_forms(self):
        import bunker_text
        from archive.schedule import away
        from archive.words import said
        polish = {f"archive.music.places_heading.{c}": f"Utwór {{track}} · {{n}} {w}" for c, w in
                  (("one", "miejsce"), ("few", "miejsca"), ("many", "miejsc"), ("other", "miejsca"))}
        polish.update({f"archive.schedule.away_days.{c}": f"{{n}} {w}" for c, w in
                       (("one", "dzień"), ("few", "dni"), ("many", "dni"), ("other", "dnia"))})
        polish.update({f"archive.schedule.reward_days.{c}": f"{{n}} {w} nagród" for c, w in
                       (("one", "dzień"), ("few", "dni"), ("many", "dni"), ("other", "dnia"))})
        polish["archive.schedule.away"] = "Nieobecność {away}: {rewards}"
        bunker_text.use(polish, language="pl")
        self.addCleanup(bunker_text.use, None)
        html = self.render("music.html", groups=[])
        self.assertIn('<html lang="pl"', html)
        self.assertIn("new Intl.PluralRules(\"pl\")", html)
        for word in ("miejsce", "miejsca", "miejsc"):
            self.assertIn(f"{{n}} {word}\"", html)
        # Counted words the Schedule keeps are counted when read, in the language read in: 5 is "many" in Polish.
        stored = away(5, 2)
        self.assertEqual(said(stored), "Nieobecność 5 dni: 2 dni nagród")
        bunker_text.use(None)
        self.assertEqual(said(stored), "Away 5 days: 2 days of rewards")

    def test_numbers_the_schedule_keeps_are_written_in_the_language_read_in(self):
        import bunker_text
        from archive.schedule import Schedule
        from archive.words import said
        stored = Schedule.price(None, {"PriceType": 2, "Price": 1200})
        self.addCleanup(bunker_text.use, None)
        self.assertEqual(said(stored), "1,200 gems")
        bunker_text.use({"archive.schedule.price_gems.one": "{count} Juwel",
                         "archive.schedule.price_gems.other": "{count} Juwelen"}, language="de")
        self.assertEqual(said(stored), "1.200 Juwelen")

    def test_numbers_on_pages_are_written_in_the_pages_language(self):
        import bunker_text
        self.addCleanup(bunker_text.use, None)
        bunker_text.use({"x": "y"}, language="fr")
        gets = [{"name": "Gold", "count": 25000, "link": "", "enhanced": False}]
        item = {"name": "Shop", "kind": "", "when": {"label": ""},
                "items": [{"name": "Box", "price": "", "term": "", "limit": 0, "step": 1, "gets": gets}]}
        html = self.render("schedule_shop.html", item=item, tabs={}, tab="shops")
        self.assertIn("×25 000", html)

    def test_schedule_note_is_behind_an_icon(self):
        for original, note in ((True, "Dates from the live service, in UTC."), (False, "Open Pod Programs once to see the original dates.")):
            html = self.render("schedule.html", tab="other", tabs=[("other", "Other")], groups=[], original=original)
            self.assertIn('<h1 class="has-info">Schedule <details class="info">', html)
            self.assertIn(note + "</div></details></h1>", html)
            self.assertEqual("Dates may include Pod Programs changes." in html, not original)

    def test_info_takes_markup_from_a_call_block(self):
        import jinja2
        env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(root / "android/app/src/main/python/archive/templates")), autoescape=True)
        import bunker_text
        bunker_text.install(env)
        html = env.from_string('{% from "_info.html" import info %}{% call info() %}<b>{{ x }}</b>{% endcall %}|{{ info(x) }}').render(x="<&>")
        self.assertEqual(html, '<details class="info"><summary aria-label="More information">i</summary><div><b>&lt;&amp;&gt;</b></div></details>'
                               '|<details class="info"><summary aria-label="More information">i</summary><div>&lt;&amp;&gt;</div></details>')


@unittest.skipUnless(os.environ.get("ARCHIVE_DUMP") and os.environ.get("ARCHIVE_MASTER"), "set ARCHIVE_DUMP and ARCHIVE_MASTER")
class RealDump(unittest.TestCase):
    def test_build_and_open_every_page(self):
        revision, master = Path(os.environ["ARCHIVE_DUMP"]), Path(os.environ["ARCHIVE_MASTER"])
        # ARCHIVE_SCENARIO: the JSON the Go library's ScenarioToJSON writes for eventmap/main.
        scenario_json = os.environ.get("ARCHIVE_SCENARIO")
        scenario = (lambda folder, target: shutil.copy(scenario_json, target) and "") if scenario_json else None
        with tempfile.TemporaryDirectory() as folder:
            summary = index.build(revision, master, Path(folder) / "archive.db", scenario=scenario)
            self.assertEqual(summary["failed"], 0)
            self.assertGreater(summary["lines"], 20000)
            self.assertTrue(index.is_current(Path(folder) / "archive.db", revision, master))
            from fastapi.testclient import TestClient
            from archive.app import create_app
            client = TestClient(create_app(revision, master, Path(folder), root / "overlays/python/web/static"))
            for path in ("/", "/story", "/story?tab=sub", "/story?tab=side", "/story?tab=recollections", "/story/main/1/1",
                         "/scene/1", "/records", "/records?tab=reports", "/records?tab=archives", "/records?tab=debris",
                         "/movies", "/search?q=cage", "/characters", "/characters/1008", "/costume/ch008001",
                         "/gallery", "/gallery?tab=events", "/gallery?tab=library", "/gallery?tab=photos", "/gallery/stills/season1",
                         "/image?path=ui/still/season1/still_main_1100101.assetbundle", "/music", "/records?tab=memoirs",
                         "/characters?tab=companions", "/characters?tab=cast", "/characters?tab=enemies", "/companion/cm001001",
                         "/gallery/library/content", "/gallery/library/report", "/schedule", "/schedule?tab=summons",
                         "/schedule?tab=events", "/schedule?tab=shops", "/schedule?tab=banners", "/schedule?tab=other",
                         "/schedule/summon/45", "/schedule/event/500", "/schedule/shop/1007"):
                self.assertEqual(client.get(path).status_code, 200, path)
            # Whom the 3D viewer can stand beside a costume, and what each can do there.
            with tempfile.TemporaryDirectory() as other:
                shutil.copy(Path(folder) / "archive.db", other)
                viewer = TestClient(create_app(revision, master, Path(other), root / "overlays/python/web/static",
                                               model=lambda *a: "", motion=lambda *a: ""))
                people = {row["asset"]: row for row in viewer.get("/viewer/company").json()}
                self.assertGreater(len(people), 250)
                moves = viewer.get(people["ch008001"]["motions"]).json()
                self.assertEqual(sum(m["idle"] for group in moves["motions"] for m in group["items"]), 1)
                self.assertEqual([face["key"] for face in moves["faces"]], ["face", "eyes", "mouth"])
                self.assertGreater(len(viewer.get(people["ch008001"]["weapons"]).json()["rows"]), 600)
                self.assertEqual(viewer.get("/viewer/ch999999/motions").status_code, 404)
            self.assertEqual(client.get("/media/movie/../list.bin").status_code, 404)
            self.assertEqual(client.get("/media/image/thumb/../list.bin").status_code, 404)
            self.assertGreater(summary["costumes"], 250)
            self.assertGreater(summary["images"], 1000)
            self.assertGreater(summary["voiced"], 20000)
            self.assertGreater(summary["tracks"], 300)
            from archive.content import Archive
            archive = Archive(Path(folder) / "archive.db", revision)
            # bgm_delay_settings is timing data, not a track.
            self.assertTrue(all(t["track"].isdigit() for g in archive.music() for t in g["tracks"]))
            # Schedule: launch summons with their shards and exchange, named weapons, and dated events.
            plan = archive.schedule()
            automata = plan.find("summons", 45)
            self.assertEqual((automata["title"], automata["runs"][0]["label"]), ("NieR:Automata Crossover Summons Vol. 1", "28 Jul 2021 – 8 Sep 2021"))
            self.assertEqual(automata["medal"]["shard"], "Shard (Automata Crossover)")
            gets = [g["name"] for x in automata["shops"][0]["items"] for g in x["gets"]]
            self.assertIn("Mock Type-4O Sword", gets)
            self.assertFalse([g for g in gets if g.startswith("Weapon ")])
            self.assertEqual(plan.find("events", 500)["title"], "Record: The Cage of Reincarnation")
            self.assertEqual(plan.timeline()[0]["label"], "July 2021")
            # Rows parked at a 2099 placeholder are undated, not "never ran"; a shard exchange dates them as on the server.
            self.assertEqual(plan.find("summons", 159)["runs"][0]["label"], "10 May 2022 – 13 Jun 2022")
            undated = [g for g in plan.summons() if g["key"] == "never"][0]
            self.assertEqual(undated["label"], "No date in the game data")
            self.assertIn(60, [s["id"] for s in undated["items"]])  # Paid Only: Water-Elemental Summons
            self.assertTrue(plan.find("summons", 60)["english"])
            # Weapons carry their art; the game's two "Defective" versions are listed too.
            weapons = {w["name"]: w for w in archive.weapons()}
            self.assertGreater(len(weapons), 600)
            self.assertEqual(weapons["Defective Akagi"]["asset"], "wp001516")
            self.assertTrue(weapons["Akagi"]["art"].endswith("wp001516_full.assetbundle"))
            # Names come from the lowest evolution step a weapon has (wp001043.5), and none is left as an id.
            self.assertIn("Hamelin Prototype Sword II", weapons)
            self.assertFalse([n for n in weapons if n.startswith("wp")])
            # Movies: the seasons' cutscenes and story scenes, the title screen, then announcements by year.
            movies = {g["name"]: g["items"] for g in archive.movies()}
            self.assertEqual(list(movies)[:4], ["Season 1 · Girl", "Season 2 · Sun/Moon", "Season 3 · People/World", "Title screen"])
            self.assertIn("The Moon IV: The Gloaming · Part 1", {m["title"] for m in movies["Season 2 · Sun/Moon"]})
            self.assertIn("2022", " ".join(movies))
            self.assertFalse([m for items in movies.values() for m in items if re.fullmatch(r"m[mv]\w*\d+", m["title"])])
            # Season 1's chapter 8 scene plays its English-voice cut.
            self.assertTrue(any(m["file"] == "mm01010801_envoice_entext.mp4" for m in movies["Season 1 · Girl"]))
            # Music: filed where each track is first heard, with the other places; silence is not a track.
            music = {g["name"]: g["tracks"] for g in archive.music()}
            if scenario:
                self.assertEqual(list(music)[:3], ["Season 1 · Girl", "Season 2 · Sun/Moon", "Season 3 · People/World"])
                self.assertIn("Battle", music)
                hina = next(t for t in music["Season 2 · Sun/Moon"] if t["track"] == "1071")
                self.assertEqual(hina["places"][0], "The Sun: Prologue")
            self.assertNotIn("9999", {t["track"] for tracks in music.values() for t in tracks})
            # A costume without full art shows its large card.
            self.assertTrue(archive.costume("ch051001")["full"].endswith("ch051001_large.assetbundle"))
            # Each costume lists its own signature moves only, and no two motions share a name.
            motions = archive.motions("ch008001")
            self.assertFalse(any("ch008004" in m["clip"] for m in motions))
            self.assertEqual(len({(m["group"], m["label"]) for m in motions}), len(motions))
            if scenario:
                # Chapters carry the game's names, and main-story lines their speakers.
                seasons = {s["season"]: s for s in archive.main_chapters()}
                self.assertEqual(seasons[2]["chapters"][0]["number"], "The Sun: Prologue")
                self.assertNotIn("Chapter", " ".join(c["number"] for s in seasons.values() for c in s["chapters"]))
                self.assertGreater(summary["speakers"], 5000)
                first = archive.scene(next(s for s in archive.scenes(area="main", season=2, chapter=102) if s["name"] == "MID_b010_0020g")["id"])
                narration = archive.scene(archive.scenes(area="main", season=2, chapter=102)[0]["id"])
                self.assertFalse(any(line["speaker"] for line in narration["lines"]))
                self.assertIn("Hina", {line["speaker"] for line in first["lines"]})
                # Stories outside the main one carry their character's or event's name.
                self.assertEqual(archive.group_title("eid", "a02020"), "Rion")
                self.assertTrue(archive.group_title("vid", "001020").startswith("Record:"))
                self.assertTrue(all(g["title"] for k in ("eid", "lid", "cid", "vid", "sid") for g in archive.sub_groups(k)))
                # The Library: every summary filed under a named chapter, event or character.
                library = {s["name"]: s for s in archive.recollections()}
                self.assertEqual(len(library), 7)
                self.assertEqual(sum(len(h["items"]) for s in library.values() for h in s["headings"]), 535)
                self.assertTrue(all(h["name"] for s in library.values() for h in s["headings"]))
                self.assertEqual([h["name"] for h in library["Character Quests"]["headings"]][:2], ["Rion", "Gayle"])
            # Gallery pictures carry names: stills by chapter, Library art by what it goes with.
            stills = archive.gallery_images("stills", "season1")
            self.assertEqual(stills[0]["items"][0]["title"], "Still 1")
            self.assertFalse([i for g in stills for i in g["items"] if "still_main" in g["name"]])
            reports = {g["name"]: g["items"] for g in archive.gallery_images("library", "report")}
            self.assertTrue(all(i["title"] for items in reports.values() for i in items))
            self.assertEqual(archive.group_label("library", "content"), "Dark Memories")
            # Companions, Memoirs and Debris with their art; the other models named where the game names them.
            companions = archive.companions()
            self.assertEqual(len(companions), 53)
            self.assertTrue(all(c["full"] for c in companions))
            memoirs = archive.memoirs()
            self.assertGreater(sum(len(g["items"]) for g in memoirs), 100)
            self.assertTrue(all(i["art"] for g in memoirs for i in g["items"]))
            self.assertGreater(sum(1 for d in archive.debris() if d["art"]), 150)
            cast = {f["family"]: f for f in archive.model_families("cast")}
            self.assertEqual(cast["ma001"]["name"], "Mama")
            enemies = {f["family"]: f for f in archive.model_families("enemies")}
            # The game's own model names first (costume.name.mt…), then boss names.
            self.assertEqual(enemies["mt008"]["name"], "Multi-limb Type")
            self.assertEqual(enemies["mt002"]["name"], "Puppet Type")
            self.assertIn("Kimono Puppet", {m["label"] for m in enemies["mt002"]["models"]})
            self.assertFalse([f for f in enemies.values() if "■" in f["name"]])
            self.assertLessEqual(sum(f["section"] == "Unnamed" for f in enemies.values()), 2)
            if scenario:
                self.assertTrue(archive.group_label("events", "001010").startswith("Record:"))
                self.assertGreater(sum(1 for s in archive.recollections() for h in s["headings"] for i in h["items"] if i["art"]), 300)
            self.assertEqual(client.get("/media/audio/../list.bin").status_code, 404)
            # The 3D viewer's glTF loader fetches embedded textures from blob: URLs.
            policy = client.get("/").headers["content-security-policy"]
            self.assertIn("connect-src 'self' blob:", policy)
            self.assertIn("img-src 'self' data: blob:", policy)


if __name__ == "__main__":
    unittest.main()
