"""Pod Programs › Mods › World › Story characters: the stand-in actors in the game data.

Uses the real master data; skipped without it. Needs the uv environment and prepared sources.
"""

import tempfile
from pathlib import Path
from types import SimpleNamespace

import android_calendar as cal
import android_challenges as ch
import android_story_characters as story
import pytest

ROOT = Path(__file__).resolve().parents[2]

ORIGINAL = ROOT / "inputs/20240404193219.bin.e"
HINA, YUZUKI, GIRL = 10113, 10114, 10105  # protagonists, by their costumes
TWO_B, RION, HINA_OTHER = 24003, 10100, 31031  # Praying Battler, Sickly Exile, another Hina costume
FIO, FIO_OTHER = 10112, 33005  # The Girl of Light, and her Summer Girl (ch019010)


class TestChoices:
    def test_only_protagonists_and_other_costumes_count(self):
        raw = {"10113": 24003, "10114": "10100", "24003": 10100, "10105": 10105, "10111": 0, "x": 1, "10112": None}
        assert story.choices({"storyCharacters": raw}) == {HINA: TWO_B, YUZUKI: RION}
        assert len(set(story.PROTAGONISTS)) == len(story.MAIN) + len(story.OTHERS)
        assert story.normal({"storyCharacters": raw}) == {"10113": 24003, "10114": 10100}
        assert list(story.normal({"storyCharacters": {"10114": 5, "10105": 6}})) == ["10105", "10114"]
        for nothing in ({}, {"storyCharacters": None}, {"storyCharacters": True}, {"storyCharacters": []}, None):
            assert story.choices(nothing) == {}
            assert not story.active(nothing)
        assert story.active({"storyCharacters": {"10113": 24003}})


@pytest.fixture(scope="class")
def master_data():
    toc, blob = cal.read_master(ORIGINAL)

    def rows(table, changed=None):
        return ch.records(toc, blob, changed or {}, table)

    def placed():
        return {r["ActorId"] for r in rows("m_actor_object")}

    def apply(choices):
        changed = {}
        n = story.apply(toc, blob, changed, {"storyCharacters": choices})
        return n, changed

    return SimpleNamespace(toc=toc, blob=blob, rows=rows, placed=placed, apply=apply)


@pytest.mark.skipif(not ORIGINAL.is_file(), reason="needs inputs/20240404193219.bin.e")
class TestGameData:
    def test_the_characters_are_costumes_the_story_places(self, master_data):
        costumes = {r["CostumeId"]: r["ActorId"] for r in master_data.rows("m_costume")}
        placed = {r["ActorId"] for r in master_data.rows("m_actor_object")}
        assets = {r["ActorId"]: r["ActorAssetId"] for r in master_data.rows("m_actor")}
        for p in story.PROTAGONISTS:
            assert assets[costumes[p]].endswith("001"), p  # each by the character's first costume
            family = assets[costumes[p]][:5]  # the story places the character, in that look or another (10H)
            assert any(assets.get(a, "")[:5] == family for a in placed), p

    def test_off_changes_nothing(self, master_data):
        for nothing in ({}, {"10113": 10113}, {"24003": 10100}, {"10113": 987654321}):
            assert master_data.apply(nothing) == (0, {}), nothing
        # Another costume of the same model changes nothing either.
        costumes = {r["CostumeId"]: r["ActorId"] for r in master_data.rows("m_costume")}
        assets = {r["ActorId"]: r["ActorAssetId"] for r in master_data.rows("m_actor")}
        same = [c for c, a in costumes.items() if c != HINA and assets.get(a) == assets[costumes[HINA]]]
        for c in same:
            assert master_data.apply({str(HINA): c}) == (0, {})

    def test_mama_papa_and_carrier_are_replaced_and_played_with_the_shown_models_own_motions(self, master_data):
        mama, papa, carrier = -4001001, -4004001, -4002001
        assert tuple(story.SIDE) == (mama, papa, carrier)
        assert story.normal({"storyCharacters": {str(mama): TWO_B, str(HINA): mama, str(papa): papa, "-5": TWO_B, str(HINA + 1): -5}}) == {
            str(mama): TWO_B,
            str(HINA): mama,
        }
        before = {r["ActorId"]: r for r in master_data.rows("m_actor")}
        costumes = {r["CostumeId"]: r["ActorId"] for r in master_data.rows("m_costume")}
        for ident, families in story.SIDE.items():  # each is an actor the story places, of the first family named
            assert before[-ident]["ActorAssetId"][:5] == families[0]
            assert -ident in master_data.placed()
        n, changed = master_data.apply({str(mama): TWO_B, str(HINA): mama, str(carrier): papa})
        assert n == 3
        after = {r["ActorId"]: r for r in master_data.rows("m_actor", changed)}
        strip = lambda r: {k: v for k, v in r.items() if k not in ("ActorId", "ActorAnimationId", "ActorAnimationControllerId")}
        # Replaced: the one that follows you is found by its actor, so its own rows take the model, in every look
        # (Mama in both her families); nothing else of the row changes.
        recast = {a: costumes[TWO_B] for a, r in before.items() if r["ActorAssetId"][:5] in ("ma001", "ma003")}
        recast.update({a: -papa for a, r in before.items() if r["ActorAssetId"][:5] == "ma002"})
        assert len(recast) == 5
        for actor, row in before.items():
            model = before[recast[actor]] if actor in recast else row
            assert after[actor] == {**row, "ActorAssetId": model["ActorAssetId"], "AnimatorAssetPath": model["AnimatorAssetPath"]}
        # Played: Hina's looks get stand-ins with Mama's model as the game had it, and Mama's own motions.
        looks = sorted(a for a, r in before.items() if r["ActorAssetId"][:5] == "ch020" and a in master_data.placed())
        new = sorted(set(after) - set(before))
        assert len(new) == len(looks)
        stand_in = dict(zip(looks, new, strict=False))
        for look, actor in stand_in.items():
            assert after[actor]["ActorAssetId"] == "ma001001"
            assert after[actor]["NameActorTextId"] == before[look]["NameActorTextId"]
            for table in ("m_actor_animation", "m_actor_animation_controller"):
                assert [strip(r) for r in master_data.rows(table, changed) if r["ActorId"] == actor] == [
                    strip(r) for r in master_data.rows(table) if r["ActorId"] == -mama
                ]
        for table, key in (
            ("m_actor", "ActorId"),
            ("m_actor_animation", "ActorAnimationId"),
            ("m_actor_animation_controller", "ActorAnimationControllerId"),
        ):
            ids = [r[key] for r in master_data.rows(table, changed)]
            assert ids == sorted(set(ids)), table
        for b, a in zip(master_data.rows("m_actor_object"), master_data.rows("m_actor_object", changed), strict=False):
            assert a["ActorId"] == stand_in.get(b["ActorId"], b["ActorId"])
        # One of them alone: no stand-in at all.
        n, changed = master_data.apply({str(papa): TWO_B})
        assert (n, sorted(changed)) == (1, ["m_actor"])

    def test_a_stand_in_has_the_costumes_model_and_the_protagonists_gestures(self, master_data):
        n, changed = master_data.apply({str(HINA): TWO_B, str(GIRL): RION})
        assert n == 2
        assert sorted(changed) == ["m_actor", "m_actor_animation", "m_actor_animation_controller", "m_actor_object"]
        costumes = {r["CostumeId"]: r for r in master_data.rows("m_costume")}
        before = {r["ActorId"]: r for r in master_data.rows("m_actor")}
        after = {r["ActorId"]: r for r in master_data.rows("m_actor", changed)}
        new = sorted(set(after) - set(before))
        looks = {
            GIRL: sorted(a for a, r in before.items() if r["ActorAssetId"].startswith("ch004") and a in master_data.placed()),
            HINA: sorted(a for a, r in before.items() if r["ActorAssetId"].startswith("ch020") and a in master_data.placed()),
        }
        assert looks[GIRL][:2] == [1004001, 1004002]  # the Cage's girl and the opening's
        assert len(new) == len(looks[GIRL]) + len(looks[HINA])
        assert min(new) > max(before)  # the table stays in id order, which the game searches by
        for table, key in (
            ("m_actor", "ActorId"),
            ("m_actor_animation", "ActorAnimationId"),
            ("m_actor_animation_controller", "ActorAnimationControllerId"),
            ("m_actor_object", "ActorObjectId"),
        ):
            ids = [r[key] for r in master_data.rows(table, changed)]
            assert ids == sorted(set(ids)), table
        for actor, row in before.items():  # every actor the game had is as it was: costumes and battles are not touched
            assert after[actor] == row
        assert master_data.rows("m_costume", changed) == master_data.rows("m_costume")
        stand_in = {}
        order = [(look, costume) for protagonist, costume in ((GIRL, RION), (HINA, TWO_B)) for look in looks[protagonist]]
        for look, costume in order:  # in the protagonists' id order, each one's looks in theirs
            source, model = before[look], before[costumes[costume]["ActorId"]]
            actor = after[new[len(stand_in)]]
            stand_in[source["ActorId"]] = actor["ActorId"]
            assert actor["ActorAssetId"] == model["ActorAssetId"]
            assert actor["AnimatorAssetPath"] == model["AnimatorAssetPath"]
            assert actor["NameActorTextId"] == source["NameActorTextId"]  # the story still names them
            strip = lambda r: {k: v for k, v in r.items() if k not in ("ActorId", "ActorAnimationId", "ActorAnimationControllerId")}
            own = [strip(r) for r in master_data.rows("m_actor_animation_controller") if r["ActorId"] == source["ActorId"]]
            got = [strip(r) for r in master_data.rows("m_actor_animation_controller", changed) if r["ActorId"] == actor["ActorId"]]
            assert got == own
            # Gestures: the protagonist's, but not its default stand, walk and run, and field gestures by the
            # name of the server's copy at the model's size.
            fam, shown = source["ActorAssetId"][:5], model["ActorAssetId"][:5]
            own = [strip(r) for r in master_data.rows("m_actor_animation") if r["ActorId"] == source["ActorId"] and not r["IsDefault"]]
            for r in own:
                if r["AssetPath"].startswith(f"general)anim_tw_{fam}_"):
                    r["AssetPath"] = r["AssetPath"].replace(f"anim_tw_{fam}_", f"anim_tw_{shown}_from_{fam}_", 1)
            got = [strip(r) for r in master_data.rows("m_actor_animation", changed) if r["ActorId"] == actor["ActorId"]]
            assert got == own
            if look in (1004001, 1020001):
                assert any("_from_" in r["AssetPath"] for r in got)  # the main looks have gestures
                assert not any(r["IsDefault"] for r in got)
        for table in ("m_actor_animation", "m_actor_animation_controller"):  # and the rows the game had stay
            assert [r for r in master_data.rows(table, changed) if r["ActorId"] not in stand_in.values()] == master_data.rows(table)
        moved = 0
        for b, a in zip(master_data.rows("m_actor_object"), master_data.rows("m_actor_object", changed), strict=False):
            assert a["ActorObjectId"] == b["ActorObjectId"]
            assert a["ActorId"] == stand_in.get(b["ActorId"], b["ActorId"])
            moved += b["ActorId"] in stand_in
        assert moved >= 8  # the girl three times (once as the opening's), Hina five

    def test_the_look_a_map_hides_by_name_keeps_its_model(self, master_data):
        # The last chapter's map switches ch019051 off by its model's name: as a stand-in it showed a second Fio.
        n, changed = master_data.apply({str(FIO): FIO_OTHER})
        assert n == 1
        before = {r["ActorId"]: r for r in master_data.rows("m_actor")}
        after = {r["ActorId"]: r for r in master_data.rows("m_actor", changed)}
        unseen = [a for a, r in before.items() if r["ActorAssetId"] in story.UNSEEN]
        assert unseen == [1019051] and unseen[0] in master_data.placed()
        looks = [a for a, r in before.items() if r["ActorAssetId"].startswith("ch019") and a in master_data.placed()]
        seen = [a for a in looks if a not in unseen and before[a]["ActorAssetId"] != "ch019010"]
        assert 1019050 in seen  # the one you walk the last chapter as
        assert len(set(after) - set(before)) == len(seen)
        was = {r["ActorObjectId"]: r["ActorId"] for r in master_data.rows("m_actor_object")}
        now = {r["ActorObjectId"]: r["ActorId"] for r in master_data.rows("m_actor_object", changed)}
        for thing, actor in was.items():
            if actor in unseen:
                assert now[thing] == actor
            elif actor in seen:
                assert after[now[thing]]["ActorAssetId"] == "ch019010"

    def test_transform_writes_game_data_the_tools_read_back(self, master_data):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out.bin.e"
            assert not ch.transform(ORIGINAL, out, {"storyCharacters": {}}, words={})
            assert not out.exists()
            assert ch.transform(ORIGINAL, out, {"storyCharacters": {str(HINA): TWO_B}}, words={})
            toc, blob = cal.read_master(out)
            actors = ch.records(toc, blob, {}, "m_actor")
            assert actors[-1]["ActorAssetId"] == "ch001001"
            assert len(actors) == len(master_data.rows("m_actor")) + 2  # Hina's two looks
            # With a challenge too: both are in the same file.
            assert ch.transform(ORIGINAL, out, {"storyCharacters": {str(HINA): TWO_B}, "slowSkills": True}, words={})
            toc, blob = cal.read_master(out)
            assert ch.records(toc, blob, {}, "m_actor")[-1]["ActorAssetId"] == "ch001001"
            assert ch.records(toc, blob, {}, "m_skill_detail") != master_data.rows("m_skill_detail")

    def test_wanted_tells_a_changed_choice_from_the_one_applied(self, master_data):
        want = ch.wanted({"storyCharacters": {"10113": 24003}}, words={})
        assert want["storyCharacters"] == {"10113": 24003}
        assert ch.wanted({}, words={})["storyCharacters"] == ch.NONE_APPLIED["storyCharacters"]
        assert "storyCharacters" in ch.DATA_MODS
        assert ch.changes_data({"storyCharacters": {"10113": 24003}})
        assert not ch.active({"storyCharacters": {"10113": 24003}})  # not a challenge: no bonus, no challenge message
