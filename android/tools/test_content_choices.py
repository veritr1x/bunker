#!/usr/bin/env python3
"""Pod Programs › Content's choices (android_content): All, None or chosen
summons and events, turned into the patcher's lists. Needs the Android Python
requirements."""
from pathlib import Path
import json, sys, tempfile, unittest
from unittest import mock

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "android/app/src/main/python"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import android_content as content  # noqa: E402
import android_patcher as ap  # noqa: E402
from web import config  # noqa: E402
from patcher.patch_masterdata import parse_id_list  # noqa: E402
from test_presets import CHAPTERS, CONFIG, MEDAL_TABLES  # noqa: E402


def lists(arguments):
    """{flag: set of IDs} for the ID-list flags."""
    out = {}
    for flag in ("--event-quests", "--banners", "--exchange-shops", "--premium-shops"):
        out[flag] = set(parse_id_list(arguments[arguments.index(flag) + 1]))
    return out


class Choices(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        (self.dir / "EntityMEventQuestChapterTable.json").write_text(json.dumps(CHAPTERS))
        for name, rows in MEDAL_TABLES.items():
            (self.dir / f"EntityM{name}Table.json").write_text(json.dumps(rows))
        patch = mock.patch.object(config, "MASTERDATA_DIR", self.dir, create=True)
        patch.start()
        self.addCleanup(patch.stop)

    def build(self, choices):
        return lists(content.arguments(content.normal(choices, CONFIG), CONFIG))

    def test_every_older_preset_builds_the_same_lists(self):
        # A player's saved preset is shown as choices; applying them unchanged must not change the game data.
        for preset, _ in ap.PRESETS + ap.SPLITS:
            self.assertEqual(lists(ap.arguments(preset, CONFIG)), self.build(content.from_preset(preset, CONFIG)), preset)

    def test_none_closes_every_summon_but_the_event_one(self):
        choices = content.everything()
        choices["summons"] = {"mode": "none", "ids": []}
        built = self.build(choices)
        self.assertEqual(built["--banners"], set(content.ids(CONFIG, "GACHA_EVENT")))
        self.assertNotIn(8170, built["--exchange-shops"])  # no summon open: no medal exchanges

    def test_a_chosen_summon_opens_with_its_own_exchange(self):
        first, second = content.members(CONFIG, "summons")[:2]
        choices = content.story_only()
        choices["summons"] = {"mode": "choose", "ids": [first[0]]}
        built = self.build(choices)
        self.assertIn(first[0], built["--banners"])
        self.assertNotIn(second[0], built["--banners"])
        self.assertIn(content.ids(CONFIG, f"SHOPS_GACHA_{first[1]}")[first[2]], built["--exchange-shops"])
        self.assertNotIn(content.ids(CONFIG, f"SHOPS_GACHA_{second[1]}")[second[2]], built["--exchange-shops"])
        self.assertIn(8170, built["--exchange-shops"])  # the summons Lunar Tear opens itself

    def test_the_shop_boxes_close_the_exchanges(self):
        choices = content.everything()
        choices["shops"] = {"summons": False, "record": False}
        built = self.build(choices)
        self.assertFalse(set(content.ids(CONFIG, "SHOPS_GACHA_ALL")) & built["--exchange-shops"])
        self.assertFalse(set(content.ids(CONFIG, "SHOPS_EVENT_ALL")) & built["--exchange-shops"])
        self.assertNotIn(8170, built["--exchange-shops"])

    def test_a_chosen_record_event_opens_with_its_shop(self):
        event, n, place = content.members(CONFIG, "record")[3]
        choices = content.story_only()
        choices["record"] = {"mode": "choose", "ids": [event]}
        built = self.build(choices)
        self.assertIn(event, built["--event-quests"])
        self.assertEqual(set(content.ids(CONFIG, "SHOPS_EVENT_ALL")) & built["--exchange-shops"], {content.ids(CONFIG, f"SHOPS_EVENT_{n}")[place]})

    def test_story_only_keeps_the_permanent_chapters(self):
        built = self.build(content.story_only())
        self.assertLessEqual({901, 99001, 300001, 701, 500001, 900001}, built["--event-quests"])
        self.assertFalse(set(content.ids(CONFIG, "EVENTS_REC_ALL")) & built["--event-quests"])

    def test_choices_are_cleaned(self):
        summons = [i for i, _, _ in content.members(CONFIG, "summons")]
        cleaned = content.normal({"summons": {"mode": "choose", "ids": [summons[0], "x", 999999999]},
                                  "record": {"mode": "choose", "ids": []}, "bonus": {"mode": "odd"}}, CONFIG)
        self.assertEqual(cleaned["summons"], {"mode": "choose", "ids": [summons[0]]})
        self.assertEqual(cleaned["record"]["mode"], "none")  # nothing chosen
        self.assertEqual(cleaned["bonus"]["mode"], "all")
        self.assertEqual(content.normal({"summons": {"mode": "choose", "ids": summons}}, CONFIG)["summons"]["mode"], "all")
        with self.assertRaises(ValueError):
            content.normal([], CONFIG)

    def test_labels(self):
        self.assertEqual(content.label(content.normal(content.everything(), CONFIG)), "everything")
        self.assertEqual(content.label(content.normal(content.story_only(), CONFIG)), "story_only")
        self.assertEqual(content.label(content.normal(content.from_preset("Gacha_3", CONFIG), CONFIG)), "custom")


class Active(unittest.TestCase):
    """active.json keeps the choices, also when Mods or Gift rebuild the game data under the same label."""

    def test_activate_keeps_the_choices(self):
        folder = Path(tempfile.mkdtemp())
        master = folder / "master.bin.e"
        master.write_bytes(b"x")
        candidate = folder / "candidate.bin.e"
        with mock.patch.object(ap, "folder", lambda: folder), mock.patch.object(ap, "validate_master", lambda path: None), \
                mock.patch.object(config, "find_master_data_bin", lambda: master, create=True), \
                mock.patch.object(ap.runtime, "prepare_data", lambda: None), \
                mock.patch.dict(sys.modules, {"android_challenges": mock.Mock(unchallenged=lambda m: m)}):
            choices = content.story_only()
            candidate.write_bytes(b"y")
            ap.activate(candidate, ap.CUSTOM, choices)
            self.assertEqual(json.loads((folder / "active.json").read_text())["choices"], choices)
            candidate.write_bytes(b"z")
            ap.activate(candidate, ap.CUSTOM)  # as Mods and Gift do
            self.assertEqual(json.loads((folder / "active.json").read_text())["choices"], choices)
            candidate.write_bytes(b"w")
            ap.activate(candidate, "Full")
            self.assertNotIn("choices", json.loads((folder / "active.json").read_text()))


if __name__ == "__main__":
    unittest.main()
