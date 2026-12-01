#!/usr/bin/env python3
"""Pod Programs › Mods › World › Story characters: the stand-in actors in the
game data. Uses the real master data; skipped without it. Needs the Android
Python requirements and prepared sources."""
from pathlib import Path
import sys, tempfile, unittest

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "android/app/src/main/python"))
import android_calendar as cal  # noqa: E402
import android_challenges as ch  # noqa: E402
import android_story_characters as story  # noqa: E402

ORIGINAL = root / "inputs/20240404193219.bin.e"
HINA, YUZUKI, GIRL = 10113, 10114, 10105  # protagonists, by their costumes
TWO_B, RION, HINA_OTHER = 24003, 10100, 31031  # Praying Battler, Sickly Exile, another Hina costume


class Choices(unittest.TestCase):
    def test_only_protagonists_and_other_costumes_count(self):
        raw = {"10113": 24003, "10114": "10100", "24003": 10100, "10105": 10105, "10111": 0, "x": 1, "10112": None}
        self.assertEqual(story.choices({"storyCharacters": raw}), {HINA: TWO_B, YUZUKI: RION})
        self.assertEqual(len(set(story.PROTAGONISTS)), len(story.MAIN) + len(story.OTHERS))
        self.assertEqual(story.normal({"storyCharacters": raw}), {"10113": 24003, "10114": 10100})
        self.assertEqual(list(story.normal({"storyCharacters": {"10114": 5, "10105": 6}})), ["10105", "10114"])
        for nothing in ({}, {"storyCharacters": None}, {"storyCharacters": True}, {"storyCharacters": []}, None):
            self.assertEqual(story.choices(nothing), {})
            self.assertFalse(story.active(nothing))
        self.assertTrue(story.active({"storyCharacters": {"10113": 24003}}))


class GameData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not ORIGINAL.is_file():
            raise unittest.SkipTest("needs inputs/20240404193219.bin.e")
        cls.toc, cls.blob = cal.read_master(ORIGINAL)

    def rows(self, table, changed=None):
        return ch.records(self.toc, self.blob, changed or {}, table)

    def placed(self):
        return {r["ActorId"] for r in self.rows("m_actor_object")}

    def apply(self, choices):
        changed = {}
        n = story.apply(self.toc, self.blob, changed, {"storyCharacters": choices})
        return n, changed

    def test_the_characters_are_costumes_the_story_places(self):
        costumes = {r["CostumeId"]: r["ActorId"] for r in self.rows("m_costume")}
        placed = {r["ActorId"] for r in self.rows("m_actor_object")}
        assets = {r["ActorId"]: r["ActorAssetId"] for r in self.rows("m_actor")}
        for p in story.PROTAGONISTS:
            self.assertTrue(assets[costumes[p]].endswith("001"), p)  # each by the character's first costume
            family = assets[costumes[p]][:5]  # the story places the character, in that look or another (10H)
            self.assertTrue(any(assets.get(a, "")[:5] == family for a in placed), p)

    def test_off_changes_nothing(self):
        for nothing in ({}, {"10113": 10113}, {"24003": 10100}, {"10113": 987654321}):
            self.assertEqual(self.apply(nothing), (0, {}), nothing)
        # Another costume of the same model changes nothing either.
        costumes = {r["CostumeId"]: r["ActorId"] for r in self.rows("m_costume")}
        assets = {r["ActorId"]: r["ActorAssetId"] for r in self.rows("m_actor")}
        same = [c for c, a in costumes.items() if c != HINA and assets.get(a) == assets[costumes[HINA]]]
        for c in same:
            self.assertEqual(self.apply({str(HINA): c}), (0, {}))

    def test_mama_papa_and_carrier_are_replaced_and_played_with_the_shown_models_own_motions(self):
        MAMA, PAPA, CARRIER = -4001001, -4004001, -4002001
        self.assertEqual(tuple(story.SIDE), (MAMA, PAPA, CARRIER))
        self.assertEqual(story.normal({"storyCharacters": {str(MAMA): TWO_B, str(HINA): MAMA, str(PAPA): PAPA, "-5": TWO_B, str(HINA + 1): -5}}),
                         {str(MAMA): TWO_B, str(HINA): MAMA})
        before = {r["ActorId"]: r for r in self.rows("m_actor")}
        costumes = {r["CostumeId"]: r["ActorId"] for r in self.rows("m_costume")}
        for ident, families in story.SIDE.items():  # each is an actor the story places, of the first family named
            self.assertEqual(before[-ident]["ActorAssetId"][:5], families[0])
            self.assertIn(-ident, self.placed())
        n, changed = self.apply({str(MAMA): TWO_B, str(HINA): MAMA, str(CARRIER): PAPA})
        self.assertEqual(n, 3)
        after = {r["ActorId"]: r for r in self.rows("m_actor", changed)}
        strip = lambda r: {k: v for k, v in r.items() if k not in ("ActorId", "ActorAnimationId", "ActorAnimationControllerId")}
        # Replaced: the one that follows you is found by its actor, so its own rows take the model, in every look
        # (Mama in both her families); nothing else of the row changes.
        recast = {a: costumes[TWO_B] for a, r in before.items() if r["ActorAssetId"][:5] in ("ma001", "ma003")}
        recast.update({a: -PAPA for a, r in before.items() if r["ActorAssetId"][:5] == "ma002"})
        self.assertEqual(len(recast), 5)
        for actor, row in before.items():
            model = before[recast[actor]] if actor in recast else row
            self.assertEqual(after[actor], {**row, "ActorAssetId": model["ActorAssetId"], "AnimatorAssetPath": model["AnimatorAssetPath"]})
        # Played: Hina's looks get stand-ins with Mama's model as the game had it, and Mama's own motions.
        looks = sorted(a for a, r in before.items() if r["ActorAssetId"][:5] == "ch020" and a in self.placed())
        new = sorted(set(after) - set(before))
        self.assertEqual(len(new), len(looks))
        stand_in = dict(zip(looks, new))
        for look, actor in stand_in.items():
            self.assertEqual(after[actor]["ActorAssetId"], "ma001001")
            self.assertEqual(after[actor]["NameActorTextId"], before[look]["NameActorTextId"])
            for table in ("m_actor_animation", "m_actor_animation_controller"):
                self.assertEqual([strip(r) for r in self.rows(table, changed) if r["ActorId"] == actor],
                                 [strip(r) for r in self.rows(table) if r["ActorId"] == -MAMA])
        for table, key in (("m_actor", "ActorId"), ("m_actor_animation", "ActorAnimationId"),
                           ("m_actor_animation_controller", "ActorAnimationControllerId")):
            ids = [r[key] for r in self.rows(table, changed)]
            self.assertEqual(ids, sorted(set(ids)), table)
        for b, a in zip(self.rows("m_actor_object"), self.rows("m_actor_object", changed)):
            self.assertEqual(a["ActorId"], stand_in.get(b["ActorId"], b["ActorId"]))
        # One of them alone: no stand-in at all.
        n, changed = self.apply({str(PAPA): TWO_B})
        self.assertEqual((n, sorted(changed)), (1, ["m_actor"]))

    def test_a_stand_in_has_the_costumes_model_and_the_protagonists_gestures(self):
        n, changed = self.apply({str(HINA): TWO_B, str(GIRL): RION})
        self.assertEqual(n, 2)
        self.assertEqual(sorted(changed), ["m_actor", "m_actor_animation", "m_actor_animation_controller", "m_actor_object"])
        costumes = {r["CostumeId"]: r for r in self.rows("m_costume")}
        before = {r["ActorId"]: r for r in self.rows("m_actor")}
        after = {r["ActorId"]: r for r in self.rows("m_actor", changed)}
        new = sorted(set(after) - set(before))
        looks = {GIRL: sorted(a for a, r in before.items() if r["ActorAssetId"].startswith("ch004") and a in self.placed()),
                 HINA: sorted(a for a, r in before.items() if r["ActorAssetId"].startswith("ch020") and a in self.placed())}
        self.assertEqual(looks[GIRL][:2], [1004001, 1004002])  # the Cage's girl and the opening's
        self.assertEqual(len(new), len(looks[GIRL]) + len(looks[HINA]))
        self.assertGreater(min(new), max(before))  # the table stays in id order, which the game searches by
        for table, key in (("m_actor", "ActorId"), ("m_actor_animation", "ActorAnimationId"),
                           ("m_actor_animation_controller", "ActorAnimationControllerId"), ("m_actor_object", "ActorObjectId")):
            ids = [r[key] for r in self.rows(table, changed)]
            self.assertEqual(ids, sorted(set(ids)), table)
        for actor in before:  # every actor the game had is as it was: costumes and battles are not touched
            self.assertEqual(after[actor], before[actor])
        self.assertEqual(self.rows("m_costume", changed), self.rows("m_costume"))
        stand_in = {}
        order = [(look, costume) for protagonist, costume in ((GIRL, RION), (HINA, TWO_B)) for look in looks[protagonist]]
        for look, costume in order:  # in the protagonists' id order, each one's looks in theirs
            source, model = before[look], before[costumes[costume]["ActorId"]]
            actor = after[new[len(stand_in)]]
            stand_in[source["ActorId"]] = actor["ActorId"]
            self.assertEqual(actor["ActorAssetId"], model["ActorAssetId"])
            self.assertEqual(actor["AnimatorAssetPath"], model["AnimatorAssetPath"])
            self.assertEqual(actor["NameActorTextId"], source["NameActorTextId"])  # the story still names them
            strip = lambda r: {k: v for k, v in r.items() if k not in ("ActorId", "ActorAnimationId", "ActorAnimationControllerId")}
            own = [strip(r) for r in self.rows("m_actor_animation_controller") if r["ActorId"] == source["ActorId"]]
            got = [strip(r) for r in self.rows("m_actor_animation_controller", changed) if r["ActorId"] == actor["ActorId"]]
            self.assertEqual(got, own)
            # Gestures: the protagonist's, but not its default stand, walk and run, and field gestures by the
            # name of the server's copy at the model's size.
            fam, shown = source["ActorAssetId"][:5], model["ActorAssetId"][:5]
            own = [strip(r) for r in self.rows("m_actor_animation") if r["ActorId"] == source["ActorId"] and not r["IsDefault"]]
            for r in own:
                if r["AssetPath"].startswith(f"general)anim_tw_{fam}_"):
                    r["AssetPath"] = r["AssetPath"].replace(f"anim_tw_{fam}_", f"anim_tw_{shown}_from_{fam}_", 1)
            got = [strip(r) for r in self.rows("m_actor_animation", changed) if r["ActorId"] == actor["ActorId"]]
            self.assertEqual(got, own)
            if look in (1004001, 1020001):
                self.assertTrue(any("_from_" in r["AssetPath"] for r in got))  # the main looks have gestures
                self.assertFalse(any(r["IsDefault"] for r in got))
        for table in ("m_actor_animation", "m_actor_animation_controller"):  # and the rows the game had stay
            self.assertEqual([r for r in self.rows(table, changed) if r["ActorId"] not in stand_in.values()], self.rows(table))
        moved = 0
        for b, a in zip(self.rows("m_actor_object"), self.rows("m_actor_object", changed)):
            self.assertEqual(a["ActorObjectId"], b["ActorObjectId"])
            self.assertEqual(a["ActorId"], stand_in.get(b["ActorId"], b["ActorId"]))
            moved += b["ActorId"] in stand_in
        self.assertGreaterEqual(moved, 8)  # the girl three times (once as the opening's), Hina five

    def test_transform_writes_game_data_the_tools_read_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out.bin.e"
            self.assertFalse(ch.transform(ORIGINAL, out, {"storyCharacters": {}}, words={}))
            self.assertFalse(out.exists())
            self.assertTrue(ch.transform(ORIGINAL, out, {"storyCharacters": {str(HINA): TWO_B}}, words={}))
            toc, blob = cal.read_master(out)
            actors = ch.records(toc, blob, {}, "m_actor")
            self.assertEqual(actors[-1]["ActorAssetId"], "ch001001")
            self.assertEqual(len(actors), len(self.rows("m_actor")) + 2)  # Hina's two looks
            # With a challenge too: both are in the same file.
            self.assertTrue(ch.transform(ORIGINAL, out, {"storyCharacters": {str(HINA): TWO_B}, "slowSkills": True}, words={}))
            toc, blob = cal.read_master(out)
            self.assertEqual(ch.records(toc, blob, {}, "m_actor")[-1]["ActorAssetId"], "ch001001")
            self.assertNotEqual(ch.records(toc, blob, {}, "m_skill_detail"), self.rows("m_skill_detail"))

    def test_wanted_tells_a_changed_choice_from_the_one_applied(self):
        want = ch.wanted({"storyCharacters": {"10113": 24003}}, words={})
        self.assertEqual(want["storyCharacters"], {"10113": 24003})
        self.assertEqual(ch.wanted({}, words={})["storyCharacters"], ch.NONE_APPLIED["storyCharacters"])
        self.assertIn("storyCharacters", ch.DATA_MODS)
        self.assertTrue(ch.changes_data({"storyCharacters": {"10113": 24003}}))
        self.assertFalse(ch.active({"storyCharacters": {"10113": 24003}}))  # not a challenge: no bonus, no challenge message


if __name__ == "__main__":
    unittest.main()
