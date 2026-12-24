#!/usr/bin/env python3
"""How live_scenes.py turns the game's animation clips into times and opacity, and finds each story's name."""

import struct

import live_scenes as ls


def clip(frames, attribute=ls.ALPHA, kind=ls.SPRITE_RENDERER):
    """An AnimationClip as UnityPy reads it: one animated value, a frame per (time, value)."""
    raw = b"".join(struct.pack("<fii4f", time, 1, 0, 0, 0, 0, value) for time, value in frames)
    return {
        "m_MuscleClip": {"m_Clip": {"data": {"m_StreamedClip": {"data": list(struct.unpack(f"<{len(raw) // 4}I", raw))}}}},
        "m_ClipBindingConstant": {"genericBindings": [{"path": 0, "attribute": attribute, "typeID": kind}]},
    }


class TestFade:
    def test_reads_the_keys_and_skips_the_frames_at_infinity(self):
        assert ls.fade(ls.curves(clip([(float("-inf"), 0), (0, 0), (0.5, 1), (float("inf"), 1)]))) == [(0, 0), (0.5, 1)]

    def test_leaves_a_clip_alone_that_moves_something_else(self):
        assert ls.fade(ls.curves(clip([(0, 0), (1, 1)], attribute=1))) is None
        assert ls.fade(ls.curves(clip([(0, 0), (1, 1)], kind=ls.TRANSFORM))) is None

    def test_a_picture_switched_off_is_not_seen_and_opacity_stays_between_none_and_full(self):
        sprite = {(0, ls.ALPHA, ls.SPRITE_RENDERER): [(0, 1), (1, 1), (2, -0.04)]}
        assert ls.fade(sprite) == [(0, 1), (1, 1), (2, 0)]
        assert ls.fade(sprite | {(0, ls.ENABLED, ls.SPRITE_RENDERER): [(0, 0), (1, 1)]}) == [(0, 0), (1, 1), (2, 0)]

    def test_reads_a_value_that_never_changes(self):
        still = clip([])
        still["m_MuscleClip"]["m_Clip"]["data"]["m_ConstantClip"] = {"data": [0.5]}
        assert ls.fade(ls.curves(still)) == [(0.0, 0.5)]


class TestPlaced:
    IN, OUT = [(0, 0), (1, 1)], [(0, 1), (1, 0)]

    def test_clips_follow_each_other_on_the_timeline(self):
        assert ls.placed([(4, 1, 1, self.OUT), (0, 1, 1, self.IN)]) == [[0, 0], [1, 1], [4, 1], [5, 0]]

    def test_a_clip_can_play_faster_and_be_cut_short(self):
        assert ls.placed([(2, 1, 2, self.IN)]) == [[2, 0], [2.5, 1]]
        assert ls.placed([(2, 0.5, 1, self.IN)]) == [[2, 0]]

    def test_equal_keys_in_between_are_dropped(self):
        assert ls.placed([(0, 3, 1, [(0, 1), (1, 1), (2, 1), (3, 0)])]) == [[0, 1], [2, 1], [3, 0]]

    def test_a_value_known_from_before_holds_until_the_first_clip(self):
        assert ls.placed([(2, 1, 1, self.IN)], before=1) == [[2, 1], [2, 0], [3, 1]]


class TestCut:
    def test_a_clip_that_starts_partway_keeps_what_is_left(self):
        keys = [(0, 0), (2, 1), (3, 0)]
        assert ls.cut(keys, 0) == keys
        assert ls.cut(keys, 1) == [(0, 0.5), (1, 1), (2, 0)]
        assert ls.cut(keys, 5) == [(0, 0)]


class TestSwitches:
    def test_when_something_is_on(self):
        assert ls.on_times([(0, 0), (1, 1), (3, 0), (4, 1)], 6) == [[1, 3], [4, 6]]
        assert ls.on_times([(0, 0)], 6) == []


class TestStories:
    def test_scenes_are_grouped_and_other_folders_left_out(self):
        found = ls.grouped(["ev0100100401", "common", "ev0100100101", "ec00600101", "ev0100200101"])
        assert found == {"ev010010": ["ev0100100101", "ev0100100401"], "ev010020": ["ev0100200101"], "ec006001": ["ec00600101"]}

    @staticmethod
    def part(*keys):
        return {"cues": [[0.17, list(keys)]]}

    def test_a_character_is_known_by_the_lines_and_an_event_by_its_number(self):
        found = ls.named({"ev004021": [self.part("vid_004021_1_1")], "lc006001": [self.part("LID_a01040_1010g_1")]})
        assert list(found) == ["lid/a01040", "vid/004021"]

    def test_another_storys_lines_are_a_copy_the_game_never_finished(self):
        stories = {
            "ec021001": [self.part("EID_a02100_3010g_1")],
            "ec022001": [self.part("EID_b02130_1010g_1"), self.part("EID_a02100_3010g_1")],
        }
        assert ls.named(stories) == {"eid/a02100": [self.part("EID_a02100_3010g_1")], "eid/b02130": [self.part("EID_b02130_1010g_1"), {}]}

    def test_a_dark_memory_without_lines_belongs_to_the_character_of_the_same_number(self):
        found = ls.named({"ec006001": [{"cues": []}], "lc006001": [self.part("LID_a01040_1010g_1")]})
        assert found["eid/a01040"] == [{}]

    def test_a_line_is_read_once(self):
        assert ls.named({"ev014010": [self.part("VID_014010_1", "VID_014010_1")]}) == {"vid/014010": [self.part("VID_014010_1")]}
