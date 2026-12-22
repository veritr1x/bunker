import io
import os
from pathlib import Path
import shutil
import struct
import tempfile
import time
import unittest
from unittest import mock
import zipfile

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.ttLib import TTFont

import game_fonts


def cff_font(chars: dict[str, int], upem: int = 1000, name: str = "Test",
             y_range: tuple[int, int] | None = None) -> bytes:
    """A CFF (OTTO) font: one square per character, with the given advance widths."""
    y0, y1 = y_range if y_range is not None else (0, upem // 2)
    order = [".notdef"] + [f"uni{ord(c):04X}" for c in chars]
    builder = FontBuilder(upem, isTTF=False)
    builder.setupGlyphOrder(order)
    builder.setupCharacterMap({ord(c): f"uni{ord(c):04X}" for c in chars})
    strings, metrics = {}, {}
    for glyph, width in [(".notdef", upem // 2)] + [(f"uni{ord(c):04X}", w) for c, w in chars.items()]:
        pen = T2CharStringPen(width, None)
        pen.moveTo((10, y0)); pen.lineTo((10, y1)); pen.lineTo((width - 10, y1)); pen.lineTo((width - 10, y0))
        pen.closePath()
        strings[glyph] = pen.getCharString()
        metrics[glyph] = (width, 10)
    builder.setupCFF(name, {"FullName": name}, strings, {})
    builder.setupHorizontalMetrics(metrics)
    builder.setupHorizontalHeader(ascent=upem * 4 // 5, descent=-upem // 5)
    builder.setupNameTable({"familyName": name, "styleName": "Regular"})
    builder.setupOS2()
    builder.setupPost()
    out = io.BytesIO()
    builder.save(out)
    return out.getvalue()


def ttf_font(chars: dict[str, int], upem: int = 1000, name: str = "TestTTF",
             y_range: tuple[int, int] | None = None) -> bytes:
    """A TrueType (glyf) font: one rectangle per character with the given advance widths and y_range."""
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    y0, y1 = y_range if y_range is not None else (0, upem // 2)
    order = [".notdef"] + [f"uni{ord(c):04X}" for c in chars]
    builder = FontBuilder(upem, isTTF=True)
    builder.setupGlyphOrder(order)
    builder.setupCharacterMap({ord(c): f"uni{ord(c):04X}" for c in chars})
    glyphs, metrics = {}, {}
    for glyph, width in [(".notdef", upem // 2)] + [(f"uni{ord(c):04X}", w) for c, w in chars.items()]:
        pen = TTGlyphPen(None)
        pen.moveTo((10, y0)); pen.lineTo((10, y1)); pen.lineTo((width - 10, y1)); pen.lineTo((width - 10, y0))
        pen.closePath()
        glyphs[glyph] = pen.glyph()
        metrics[glyph] = (width, 10)
    builder.setupGlyf(glyphs)
    builder.setupHorizontalMetrics(metrics)
    builder.setupHorizontalHeader(ascent=upem * 4 // 5, descent=-upem // 5)
    builder.setupNameTable({"familyName": name, "styleName": "Regular"})
    builder.setupOS2()
    builder.setupPost()
    out = io.BytesIO()
    builder.save(out)
    return out.getvalue()


def advance(font: bytes | TTFont, char: str) -> int:
    font = font if isinstance(font, TTFont) else TTFont(io.BytesIO(font))
    return font["hmtx"][font.getBestCmap()[ord(char)]][0]


def height(font: bytes | TTFont, char: str) -> int:
    """The top of a character's outline."""
    from fontTools.pens.boundsPen import BoundsPen
    font = font if isinstance(font, TTFont) else TTFont(io.BytesIO(font))
    glyphs = font.getGlyphSet()
    pen = BoundsPen(glyphs)
    glyphs[font.getBestCmap()[ord(char)]].draw(pen)
    return pen.bounds[3]


def has_mark(font: bytes) -> bool:
    return any(game_fonts.MARK in str(r) for r in TTFont(io.BytesIO(font))["name"].names)


class MergeFont(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sans = game_fonts.noto("NotoSans-600.ttf")
        cls.han = game_fonts.noto("NotoSansSC-600.ttf")
        cls.merged = game_fonts.merge_font(cff_font({"A": 600, "Ж": 1000}), cls.sans)

    def test_cff_becomes_truetype(self):
        font = TTFont(io.BytesIO(self.merged))
        self.assertIn("glyf", font)
        self.assertNotIn("CFF ", font)

    def test_replaced_letters_come_from_noto(self):
        self.assertEqual(advance(self.merged, "Ж"), advance(self.sans, "Ж"))
        self.assertNotEqual(advance(self.merged, "Ж"), 1000)
        self.assertEqual(advance(self.merged, "A"), 600)
        cmap = TTFont(io.BytesIO(self.merged)).getBestCmap()
        for c in "żệά":
            self.assertIn(ord(c), cmap, c)

    def test_noto_letters_take_the_game_letter_heights(self):
        # Every square in the test font is 500 high: its capital (H) and x-height are 500.
        merged = game_fonts.merge_font(cff_font({"A": 600, "H": 700, "x": 500, "Ж": 1000}), self.sans)
        cap, small = height(self.sans, "Н"), height(self.sans, "х")  # Noto's Cyrillic En and small ha
        self.assertAlmostEqual(height(merged, "Ж"), 500, delta=3)  # capital → the game's capital height
        self.assertAlmostEqual(height(merged, "х"), 500, delta=3)  # lowercase → the game's x-height
        self.assertAlmostEqual(height(merged, "Ğ"), height(self.sans, "Ğ") * 500 / cap, delta=3)  # accent kept in proportion
        self.assertAlmostEqual(height(merged, "ż"), height(self.sans, "ż") * 500 / small, delta=3)
        self.assertAlmostEqual(advance(merged, "Ж"), advance(self.sans, "Ж") * 500 / cap, delta=2)
        self.assertEqual(height(merged, "H"), 500)  # the game's own letters stay

    def test_added_letters_only_fill_gaps(self):
        merged = game_fonts.merge_font(cff_font({"A": 600, "简": 777}), self.sans, self.han)
        self.assertEqual(advance(merged, "简"), 777)
        self.assertEqual(advance(merged, "们"), advance(self.han, "们"))

    def test_other_units_per_em(self):
        merged = game_fonts.merge_font(cff_font({"A": 1200, "Ж": 2048}, upem=2048), self.sans)
        self.assertEqual(TTFont(io.BytesIO(merged))["head"].unitsPerEm, 2048)
        self.assertAlmostEqual(advance(merged, "Ж"), advance(self.sans, "Ж") * 2048 / 1000, delta=1)

    def test_merge_is_idempotent(self):
        self.assertTrue(has_mark(self.merged))
        self.assertEqual(game_fonts.merge_font(self.merged, self.sans), self.merged)

    def test_layout_tables_dropped(self):
        font = TTFont(io.BytesIO(self.merged))
        for tag in ("GSUB", "GPOS", "vmtx", "VORG"):
            self.assertNotIn(tag, font, tag)

    def test_line_metrics_stay_the_game_fonts(self):
        # Noto's taller ascent/descent must not move the game's text (English included).
        game = cff_font({"A": 600, "Ж": 1000})
        before, after = TTFont(io.BytesIO(game)), TTFont(io.BytesIO(self.merged))
        for table, fields in (("hhea", ("ascent", "descent", "lineGap")),
                              ("OS/2", ("sTypoAscender", "sTypoDescender", "sTypoLineGap", "usWinAscent", "usWinDescent"))):
            for field in fields:
                self.assertEqual(getattr(after[table], field), getattr(before[table], field), f"{table}.{field}")

    def test_game_glyph_kept_where_noto_has_none(self):
        # U+03E2 (Coptic Ϣ) is in the replaced Greek range, but Noto Sans has no glyph for it.
        merged = game_fonts.merge_font(cff_font({"A": 600, "Ϣ": 555}), self.sans)
        self.assertEqual(advance(merged, "Ϣ"), 555)

    def test_default_replaces_punctuation_for_western_builds(self):
        # Default global builds keep proportional Latin Noto punctuation so Western text
        # (e.g. English "isn’t", Italian "l’") never gets 1000-em Japanese full-width quotes.
        game = cff_font({"A": 600, "Ж": 1000, "—": 1000, "‘": 1000, "’": 1000, "“": 1000, "”": 1000, "…": 1000})
        merged = game_fonts.merge_font(game, self.sans, self.han)
        for ch in "—‘’“”…":
            self.assertEqual(advance(merged, ch), advance(self.sans, ch), ch)
        self.assertEqual(advance(merged, "Ж"), advance(self.sans, "Ж"))

    def test_keep_cjk_punct_opt_in_preserves_fullwidth_punctuation(self):
        # Opt-in --keep-cjk-punct preserves native full-width — ‘ ’ “ ” … in CJK fonts while still
        # replacing Cyrillic/Greek/Latin Extended, stays idempotent, and is not overwritten by default.
        game = cff_font({"A": 600, "Ж": 1000, "—": 1000, "‘": 1000, "’": 1000, "“": 1000, "”": 1000, "…": 1000})
        merged = game_fonts.merge_font(game, self.sans, self.han, keep_cjk_punct=True)
        for ch in "—‘’“”…":
            self.assertEqual(advance(merged, ch), 1000, ch)
        self.assertEqual(advance(merged, "Ж"), advance(self.sans, "Ж"))
        self.assertTrue(has_mark(merged))
        self.assertTrue(game_fonts._marked(TTFont(io.BytesIO(merged)), game_fonts.MARK_CJK_PUNCT))
        # Idempotent under --keep-cjk-punct and protected against accidental default re-patching.
        self.assertEqual(game_fonts.merge_font(merged, self.sans, self.han, keep_cjk_punct=True), merged)
        self.assertEqual(game_fonts.merge_font(merged, self.sans, self.han), merged)

    def test_keep_cjk_punct_rejects_default_patched_font(self):
        # Default patching already stripped native CJK punctuation; --keep-cjk-punct cannot restore it.
        game = cff_font({"A": 600, "Ж": 1000, "’": 1000, "…": 1000})
        default_patched = game_fonts.merge_font(game, self.sans, self.han)
        with self.assertRaises(RuntimeError) as caught:
            game_fonts.merge_font(default_patched, self.sans, self.han, keep_cjk_punct=True)
        self.assertIn("original unpatched", str(caught.exception))

    def test_cjk_punct_font_plans_keep_default_unchanged(self):
        self.assertTrue(all(not g.keep_cjk_punct for g in game_fonts.GAME_FONTS))
        self.assertTrue(all(g.replace_cjk is None for g in game_fonts.GAME_FONTS))
        by_name = {g.name: g for g in game_fonts.cjk_punct_fonts()}
        self.assertTrue(by_name["FOT-RodinPro-DB"].keep_cjk_punct)
        self.assertTrue(by_name["A-OTF-TalkingStd-Regular"].keep_cjk_punct)
        self.assertFalse(by_name["MPFBCalifornianText-Roman"].keep_cjk_punct)

    def test_match_cjk_metrics_aligns_vertical_center(self):
        # Synthetic CJK font centered at y=300 (0..600) shifted to match game center y=450 (+150).
        cjk = TTFont(io.BytesIO(ttf_font({"国": 1000, "永": 1000, "…": 1000}, y_range=(0, 600))))
        dy = game_fonts._match_cjk_metrics(cjk, 450.0)
        self.assertEqual(dy, 150.0)
        for ch in "国永…":
            bounds = game_fonts._bounds(cjk, ch)
            self.assertEqual((bounds[1], bounds[3]), (150, 750), ch)
            self.assertEqual(advance(cjk, ch), 1000, ch)

    def test_cjk_unified_replaces_existing_hanzi_and_aligns_baseline(self):
        game = cff_font({"A": 600, "Ж": 1000, "国": 980, "永": 980, "…": 980}, y_range=(100, 900))  # center=500
        cjk_unified = ttf_font({"国": 1000, "永": 1000, "简": 1000, "…": 1000}, y_range=(0, 600))  # center=300
        merged = game_fonts.merge_font(game, self.sans, None, keep_cjk_punct=True, replace_cjk=cjk_unified)
        self.assertTrue(has_mark(merged))
        self.assertTrue(game_fonts._marked(TTFont(io.BytesIO(merged)), game_fonts.MARK_CJK_UNIFIED))
        # Idempotent in unified mode and protected against accidental default / cjk-punct re-patching.
        self.assertEqual(
            game_fonts.merge_font(merged, self.sans, None, keep_cjk_punct=True, replace_cjk=cjk_unified),
            merged,
        )
        self.assertEqual(game_fonts.merge_font(merged, self.sans, self.han), merged)
        self.assertEqual(game_fonts.merge_font(merged, self.sans, self.han, keep_cjk_punct=True), merged)
        for ch in "国永简…":
            self.assertEqual(advance(merged, ch), 1000, ch)
            bounds = game_fonts._bounds(TTFont(io.BytesIO(merged)), ch)
            self.assertEqual((bounds[1], bounds[3]), (200, 800), ch)  # shifted +200 -> center 500
        self.assertEqual(advance(merged, "A"), 600)
        self.assertEqual(advance(merged, "Ж"), advance(self.sans, "Ж"))

    def test_cjk_unified_upgrades_default_patched_font_and_stays_idempotent(self):
        # A font patched in default mode (MARK) must NOT be silently skipped when upgrading to replace_cjk.
        game = cff_font({"A": 600, "Ж": 1000, "国": 980, "永": 980, "…": 980, "“": 980}, y_range=(100, 900))
        default_patched = game_fonts.merge_font(game, self.sans, self.han)
        self.assertEqual(advance(default_patched, "…"), advance(self.sans, "…"))
        self.assertEqual(advance(default_patched, "国"), 980)

        cjk_unified = ttf_font({"国": 1000, "永": 1000, "简": 1000, "…": 1000, "“": 1000}, y_range=(0, 600))
        upgraded = game_fonts.merge_font(
            default_patched, self.sans, None, keep_cjk_punct=True, replace_cjk=cjk_unified,
        )
        self.assertNotEqual(upgraded, default_patched)
        tt = TTFont(io.BytesIO(upgraded))
        self.assertTrue(game_fonts._marked(tt, game_fonts.MARK_CJK_UNIFIED))
        version = tt["name"].getDebugName(5) or ""
        self.assertEqual(version.count(game_fonts.MARK), 1, version)
        for ch in "国永简…“":
            self.assertEqual(advance(upgraded, ch), 1000, ch)
            bounds = game_fonts._bounds(tt, ch)
            self.assertEqual((bounds[1], bounds[3]), (200, 800), ch)
        # Second unified pass is idempotent.
        self.assertEqual(
            game_fonts.merge_font(upgraded, self.sans, None, keep_cjk_punct=True, replace_cjk=cjk_unified),
            upgraded,
        )

    def test_cjk_unified_font_plans_and_missing_dir_error(self):
        unified_serif = {g.name: g for g in game_fonts.cjk_unified_fonts(story_serif=True)}
        self.assertEqual(unified_serif["FOT-RodinPro-DB"].replace_cjk, "NotoSansSC-Unified-600.ttf")
        self.assertEqual(unified_serif["FOT-RodinPro-DB"].cjk_face, "sans")
        self.assertEqual(unified_serif["A-OTF-TalkingStd-Regular"].replace_cjk, "NotoSerifSC-Unified-450.ttf")
        self.assertEqual(unified_serif["A-OTF-TalkingStd-Regular"].cjk_face, "serif")
        self.assertEqual(unified_serif["MPFBCalifornianText-Roman"].replace_cjk, "NotoSerifSC-Unified-400.ttf")
        self.assertEqual(unified_serif["MPFBCalifornianText-Roman"].cjk_face, "serif")
        self.assertTrue(unified_serif["FOT-RodinPro-DB"].keep_cjk_punct)
        self.assertTrue(unified_serif["A-OTF-TalkingStd-Regular"].keep_cjk_punct)
        self.assertFalse(unified_serif["MPFBCalifornianText-Roman"].keep_cjk_punct)

        unified_sans = {g.name: g for g in game_fonts.cjk_unified_fonts(story_serif=False)}
        self.assertEqual(unified_sans["A-OTF-TalkingStd-Regular"].replace_cjk, "NotoSansSC-Unified-400.ttf")
        self.assertEqual(unified_sans["A-OTF-TalkingStd-Regular"].cjk_face, "sans")

        with tempfile.TemporaryDirectory() as empty, self.assertRaises(FileNotFoundError) as caught:
            game_fonts.noto_cjk_unified("NotoSansSC-Unified-600.ttf", directory=Path(empty))
        self.assertIn("make_noto_subsets.py --cjk-unified", str(caught.exception))

    def test_cjk_unified_face_switch_rejected_and_same_face_idempotent(self):
        game = cff_font({"A": 600, "Ж": 1000, "国": 980, "永": 980, "…": 980}, y_range=(100, 900))
        serif_cjk = ttf_font({"国": 1000, "永": 1000, "简": 1000, "…": 1000}, y_range=(0, 600))
        sans_cjk = ttf_font({"国": 920, "永": 920, "简": 920, "…": 920}, y_range=(0, 600))

        serif_merged = game_fonts.merge_font(
            game, self.sans, None, keep_cjk_punct=True, replace_cjk=serif_cjk, cjk_face="serif",
        )
        self.assertTrue(game_fonts._marked(TTFont(io.BytesIO(serif_merged)), game_fonts.MARK_CJK_UNIFIED_SERIF))
        self.assertEqual(advance(serif_merged, "国"), 1000)
        self.assertEqual(
            game_fonts.merge_font(
                serif_merged, self.sans, None, keep_cjk_punct=True, replace_cjk=serif_cjk, cjk_face="serif",
            ),
            serif_merged,
        )
        self.assertEqual(game_fonts.merge_font(serif_merged, self.sans, self.han), serif_merged)
        self.assertEqual(game_fonts.merge_font(serif_merged, self.sans, self.han, keep_cjk_punct=True), serif_merged)
        with self.assertRaises(RuntimeError) as caught:
            game_fonts.merge_font(
                serif_merged, self.sans, None, keep_cjk_punct=True, replace_cjk=sans_cjk, cjk_face="sans",
            )
        self.assertIn("original unpatched", str(caught.exception))

        sans_merged = game_fonts.merge_font(
            game, self.sans, None, keep_cjk_punct=True, replace_cjk=sans_cjk, cjk_face="sans",
        )
        self.assertTrue(game_fonts._marked(TTFont(io.BytesIO(sans_merged)), game_fonts.MARK_CJK_UNIFIED_SANS))
        self.assertEqual(advance(sans_merged, "国"), 920)
        self.assertEqual(
            game_fonts.merge_font(
                sans_merged, self.sans, None, keep_cjk_punct=True, replace_cjk=sans_cjk, cjk_face="sans",
            ),
            sans_merged,
        )
        self.assertEqual(game_fonts.merge_font(sans_merged, self.sans, self.han), sans_merged)
        self.assertEqual(game_fonts.merge_font(sans_merged, self.sans, self.han, keep_cjk_punct=True), sans_merged)
        with self.assertRaises(RuntimeError) as caught:
            game_fonts.merge_font(
                sans_merged, self.sans, None, keep_cjk_punct=True, replace_cjk=serif_cjk, cjk_face="serif",
            )
        self.assertIn("original unpatched", str(caught.exception))

        untagged_merged = game_fonts.merge_font(
            game, self.sans, None, keep_cjk_punct=True, replace_cjk=serif_cjk,
        )
        for target_face, target_cjk in (("serif", serif_cjk), ("sans", sans_cjk)):
            with self.assertRaises(RuntimeError) as caught:
                game_fonts.merge_font(
                    untagged_merged, self.sans, None, keep_cjk_punct=True,
                    replace_cjk=target_cjk, cjk_face=target_face,
                )
            self.assertIn("original unpatched", str(caught.exception))

        with self.assertRaises(ValueError):
            game_fonts.merge_font(game, self.sans, None, replace_cjk=serif_cjk, cjk_face="mono")
        with self.assertRaises(ValueError):
            game_fonts.merge_font(game, self.sans, None, cjk_face="serif")


def _align(data: bytearray, n: int):
    data += b"\0" * ((-len(data)) % n)


def unity_file(objects: list[tuple[int, int, bytes]], version: int = 21, big_endian: bool = False) -> bytes:
    """A serialized file (format 21, no type tree) holding objects (path id, class id, body)."""
    classes = sorted({cls for _, cls, _ in objects})
    meta = bytearray(b"2019.4.9f1\0" + struct.pack("<i", 13) + b"\0")
    meta += struct.pack("<i", len(classes))
    for cls in classes:
        meta += struct.pack("<ibh", cls, 0, -1) + (b"\0" * 16 if cls == 114 else b"") + b"\0" * 16
    meta += struct.pack("<i", len(objects))
    entries, body, start = [], bytearray(), 0
    for path_id, cls, data in objects:
        _align(body, 8)
        entries.append((path_id, len(body), len(data), classes.index(cls)))
        body += data
    for path_id, offset, size, index in entries:
        while (20 + len(meta)) % 4:
            meta += b"\0"
        meta += struct.pack("<qIIi", path_id, offset, size, index)
    meta += struct.pack("<iii", 0, 0, 0) + b"\0"
    data_offset = 20 + len(meta)
    data_offset += (-data_offset) % 16
    header = struct.pack(">IIII", len(meta), data_offset + len(body), version, data_offset) + bytes([int(big_endian), 0, 0, 0])
    out = bytearray(header + meta)
    _align(out, 16)
    return bytes(out + body)


def font_object(name: str, font: bytes, tail: bytes = b"\x01\x02\x03\x04") -> bytes:
    """A Font object's body: m_Name, some fields, m_FontData, more fields."""
    encoded = name.encode()
    body = bytearray(struct.pack("<i", len(encoded)) + encoded)
    _align(body, 4)
    body += struct.pack("<fii", 1.5, 0, 7)
    body += struct.pack("<i", len(font)) + font
    _align(body, 4)
    return bytes(body + tail)


def layout(path):
    """(path id, start, size, class id) of each object, and the data offset."""
    return game_fonts._layout(open(path, "rb"))


class UnityFiles(unittest.TestCase):
    def setUp(self):
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.font = cff_font({"A": 600})
        self.other = b"behaviour" * 3
        self.texture = b"texture!" * 5
        self.src = self.dir / "src"
        self.src.write_bytes(unity_file([(1, 114, self.other), (3, 128, font_object("X", self.font)), (7, 28, self.texture)]))

    def test_read_fonts(self):
        self.assertEqual(game_fonts.read_fonts(self.src), {"X": self.font})

    def test_replace_font_keeps_other_objects(self):
        new = cff_font({"A": 600, "B": 700, "C": 800})
        dst = self.dir / "dst"
        game_fonts.replace_fonts(self.src, dst, {"X": new})
        self.assertEqual(game_fonts.read_fonts(dst), {"X": new})
        data = dst.read_bytes()
        objects, data_offset = layout(dst)
        bodies = {path_id: data[data_offset + start:data_offset + start + size] for path_id, start, size, _ in objects}
        self.assertEqual(bodies[1], self.other)
        self.assertEqual(bodies[7], self.texture)
        self.assertTrue(bodies[3].endswith(b"\x01\x02\x03\x04"))
        self.assertTrue(all(start % 8 == 0 for _, start, _, _ in objects))
        self.assertEqual(struct.unpack(">I", data[4:8])[0], len(data))

    def test_replace_streams_other_objects(self):
        big = bytes(range(256)) * (4 << 12)  # 4 MB
        self.src.write_bytes(unity_file([(1, 49, big), (3, 128, font_object("X", self.font))]))
        real_open = open

        class Limited:
            def __init__(self, handle):
                self.handle = handle

            def read(self, n=-1):
                if n < 0 or n > 1 << 20:
                    raise AssertionError(f"read({n}) holds too much at once")
                return self.handle.read(n)

            def __getattr__(self, name):
                return getattr(self.handle, name)

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                self.handle.close()

        def limited_open(path, mode="r", *args, **kwargs):
            return Limited(real_open(path, mode, *args, **kwargs))

        dst = self.dir / "dst"
        with mock.patch.object(game_fonts, "open", limited_open, create=True):
            game_fonts.replace_fonts(self.src, dst, {"X": cff_font({"A": 600, "B": 700})})
        objects, data_offset = layout(dst)
        start, size = next((s, n) for p, s, n, _ in objects if p == 1)
        self.assertEqual(dst.read_bytes()[data_offset + start:data_offset + start + size], big)

    def test_unsupported_format(self):
        for version, big in ((22, False), (21, True)):
            self.src.write_bytes(unity_file([(3, 128, font_object("X", self.font))], version=version, big_endian=big))
            with self.assertRaises(game_fonts.UnityFileError):
                game_fonts.read_fonts(self.src)

    def test_unknown_font_name(self):
        with self.assertRaises(game_fonts.UnityFileError):
            game_fonts.replace_fonts(self.src, self.dir / "dst", {"Y": self.font})

    def test_missing_font_is_an_error(self):
        before = self.src.read_bytes()
        with self.assertRaises(RuntimeError) as caught:
            game_fonts.patch_game_fonts([self.src], log=lambda m: None)
        self.assertIn("FOT-RodinPro-DB", str(caught.exception))
        self.assertEqual(self.src.read_bytes(), before)

    def test_patch_game_fonts_in_place(self):
        fonts = [(i + 2, 128, font_object(g.name, cff_font({"A": 600, "Ж": 1000}, name=f"F{i}")))
                 for i, g in enumerate(game_fonts.GAME_FONTS)]
        self.src.write_bytes(unity_file([(1, 114, self.other)] + fonts))
        lines = []
        game_fonts.patch_game_fonts([self.src], log=lines.append)
        found = game_fonts.read_fonts(self.src)
        for g in game_fonts.GAME_FONTS:
            self.assertTrue(has_mark(found[g.name]), g.name)
        self.assertIn("Fonts: added letters to FOT-RodinPro-DB", lines)
        once = self.src.read_bytes()
        game_fonts.patch_game_fonts([self.src], log=lambda m: None)
        self.assertEqual(self.src.read_bytes(), once)

    def test_patch_game_fonts_keep_cjk_punct_in_place(self):
        fonts = [(i + 2, 128, font_object(
            g.name, cff_font({"A": 600, "Ж": 1000, "“": 1000, "…": 1000}, name=f"F{i}")
        )) for i, g in enumerate(game_fonts.GAME_FONTS)]
        self.src.write_bytes(unity_file([(1, 114, self.other)] + fonts))
        game_fonts.patch_game_fonts([self.src], log=lambda m: None, keep_cjk_punct=True)
        found = game_fonts.read_fonts(self.src)
        self.assertEqual(advance(found["FOT-RodinPro-DB"], "“"), 1000)
        self.assertEqual(advance(found["A-OTF-TalkingStd-Regular"], "…"), 1000)
        serif = game_fonts.noto("NotoSerif-400.ttf")
        self.assertEqual(advance(found["MPFBCalifornianText-Roman"], "“"), advance(serif, "“"))
        once = self.src.read_bytes()
        game_fonts.patch_game_fonts([self.src], log=lambda m: None, keep_cjk_punct=True)
        self.assertEqual(self.src.read_bytes(), once)

    def test_patch_game_fonts_default_then_upgrade_to_cjk_unified(self):
        fonts = [(i + 2, 128, font_object(
            g.name, cff_font({"A": 600, "Ж": 1000, "国": 980, "永": 980, "…": 980}, name=f"F{i}", y_range=(100, 900))
        )) for i, g in enumerate(game_fonts.GAME_FONTS)]
        self.src.write_bytes(unity_file([(1, 114, self.other)] + fonts))
        game_fonts.patch_game_fonts([self.src], log=lambda m: None)

        cjk_dir = self.dir / "unified"
        cjk_dir.mkdir()
        synth = ttf_font({"国": 1000, "永": 1000, "简": 1000, "…": 1000}, y_range=(0, 600))
        for fname in ("NotoSansSC-Unified-600.ttf", "NotoSerifSC-Unified-450.ttf", "NotoSerifSC-Unified-400.ttf"):
            (cjk_dir / fname).write_bytes(synth)

        lines = []
        game_fonts.patch_game_fonts([self.src], log=lines.append, cjk_unified=True, cjk_dir=cjk_dir)
        self.assertIn("Fonts: added letters to FOT-RodinPro-DB", lines)
        found = game_fonts.read_fonts(self.src)
        expected_marks = {
            "FOT-RodinPro-DB": game_fonts.MARK_CJK_UNIFIED_SANS,
            "A-OTF-TalkingStd-Regular": game_fonts.MARK_CJK_UNIFIED_SERIF,
            "MPFBCalifornianText-Roman": game_fonts.MARK_CJK_UNIFIED_SERIF,
        }
        for name, expected_mark in expected_marks.items():
            self.assertTrue(game_fonts._marked(TTFont(io.BytesIO(found[name])), expected_mark), name)
        self.assertEqual(advance(found["FOT-RodinPro-DB"], "国"), 1000)
        self.assertEqual(advance(found["FOT-RodinPro-DB"], "…"), 1000)
        once = self.src.read_bytes()
        game_fonts.patch_game_fonts([self.src], log=lambda m: None, cjk_unified=True, cjk_dir=cjk_dir)
        self.assertEqual(self.src.read_bytes(), once)

    def _three_unity_files(self, subdir: str) -> list[Path]:
        folder = self.dir / subdir
        folder.mkdir()
        paths = []
        for i, g in enumerate(game_fonts.GAME_FONTS):
            path = folder / f"font_{i}"
            font = cff_font({"A": 600, "Ж": 1000, "国": 980, "永": 980, "…": 980}, name=f"F{i}", y_range=(100, 900))
            path.write_bytes(unity_file([(1, 114, self.other), (i + 2, 128, font_object(g.name, font))]))
            paths.append(path)
        return paths

    def test_patch_game_fonts_story_face_switch_rejected_leaves_all_files_intact(self):
        cjk_dir = self.dir / "unified_faces"
        cjk_dir.mkdir()
        (cjk_dir / "NotoSansSC-Unified-600.ttf").write_bytes(
            ttf_font({"国": 1000, "永": 1000, "简": 1000, "…": 1000}, y_range=(0, 600))
        )
        (cjk_dir / "NotoSerifSC-Unified-450.ttf").write_bytes(
            ttf_font({"国": 1000, "永": 1000, "简": 1000, "…": 1000}, y_range=(0, 600))
        )
        (cjk_dir / "NotoSansSC-Unified-400.ttf").write_bytes(
            ttf_font({"国": 920, "永": 920, "简": 920, "…": 920}, y_range=(0, 600))
        )
        (cjk_dir / "NotoSerifSC-Unified-400.ttf").write_bytes(
            ttf_font({"国": 1000, "永": 1000, "简": 1000, "…": 1000}, y_range=(0, 600))
        )

        # Serif build -> same-mode rerun idempotent -> switching to sans raises and leaves every byte intact.
        serif_files = self._three_unity_files("serif_build")
        game_fonts.patch_game_fonts(serif_files, log=lambda m: None, cjk_unified=True, story_serif=True, cjk_dir=cjk_dir)
        talking = game_fonts.read_fonts(serif_files[1])["A-OTF-TalkingStd-Regular"]
        self.assertEqual(advance(talking, "国"), 1000)
        self.assertTrue(game_fonts._marked(TTFont(io.BytesIO(talking)), game_fonts.MARK_CJK_UNIFIED_SERIF))
        serif_snapshot = [p.read_bytes() for p in serif_files]

        game_fonts.patch_game_fonts(serif_files, log=lambda m: None, cjk_unified=True, story_serif=True, cjk_dir=cjk_dir)
        self.assertEqual([p.read_bytes() for p in serif_files], serif_snapshot)

        with self.assertRaises(RuntimeError) as caught:
            game_fonts.patch_game_fonts(serif_files, log=lambda m: None, cjk_unified=True, story_serif=False, cjk_dir=cjk_dir)
        self.assertIn("original unpatched", str(caught.exception))
        self.assertEqual([p.read_bytes() for p in serif_files], serif_snapshot)
        self.assertEqual(sorted(p.name for p in serif_files[0].parent.iterdir()), sorted(p.name for p in serif_files))

        # Fresh sans build -> same-mode rerun idempotent -> switching to serif raises and leaves every byte intact.
        sans_files = self._three_unity_files("sans_build")
        game_fonts.patch_game_fonts(sans_files, log=lambda m: None, cjk_unified=True, story_serif=False, cjk_dir=cjk_dir)
        talking_sans = game_fonts.read_fonts(sans_files[1])["A-OTF-TalkingStd-Regular"]
        self.assertEqual(advance(talking_sans, "国"), 920)
        self.assertTrue(game_fonts._marked(TTFont(io.BytesIO(talking_sans)), game_fonts.MARK_CJK_UNIFIED_SANS))
        sans_snapshot = [p.read_bytes() for p in sans_files]

        game_fonts.patch_game_fonts(sans_files, log=lambda m: None, cjk_unified=True, story_serif=False, cjk_dir=cjk_dir)
        self.assertEqual([p.read_bytes() for p in sans_files], sans_snapshot)

        with self.assertRaises(RuntimeError) as caught:
            game_fonts.patch_game_fonts(sans_files, log=lambda m: None, cjk_unified=True, story_serif=True, cjk_dir=cjk_dir)
        self.assertIn("original unpatched", str(caught.exception))
        self.assertEqual([p.read_bytes() for p in sans_files], sans_snapshot)
        self.assertEqual(sorted(p.name for p in sans_files[0].parent.iterdir()), sorted(p.name for p in sans_files))

    def test_patch_game_fonts_missing_story_subset_leaves_all_files_intact(self):
        files = self._three_unity_files("missing_subset")
        before = [p.read_bytes() for p in files]
        partial_dir = self.dir / "partial_unified"
        partial_dir.mkdir()
        (partial_dir / "NotoSansSC-Unified-600.ttf").write_bytes(
            ttf_font({"国": 1000, "永": 1000, "简": 1000, "…": 1000}, y_range=(0, 600))
        )

        for story_serif, missing_name in (
            (True, "NotoSerifSC-Unified-450.ttf"),
            (False, "NotoSansSC-Unified-400.ttf"),
        ):
            logs = []
            with self.assertRaises(FileNotFoundError) as caught:
                game_fonts.patch_game_fonts(
                    files, log=logs.append, cjk_unified=True, story_serif=story_serif, cjk_dir=partial_dir,
                )
            self.assertIn(missing_name, str(caught.exception))
            self.assertEqual(logs, [])
            self.assertEqual([p.read_bytes() for p in files], before)
            self.assertEqual(sorted(p.name for p in files[0].parent.iterdir()), sorted(p.name for p in files))

    def test_patch_game_fonts_staging_failure_cleans_up_and_leaves_all_files_intact(self):
        files = self._three_unity_files("staging_failure")
        before = [p.read_bytes() for p in files]
        real_replace = game_fonts.replace_fonts
        calls = 0

        def fail_on_second(src, dst, fonts):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("simulated staging write failure")
            return real_replace(src, dst, fonts)

        logs = []
        with mock.patch.object(game_fonts, "replace_fonts", side_effect=fail_on_second):
            with self.assertRaises(OSError) as caught:
                game_fonts.patch_game_fonts(files, log=logs.append)
        self.assertIn("simulated staging write failure", str(caught.exception))
        self.assertEqual(logs, [])
        self.assertEqual([p.read_bytes() for p in files], before)
        self.assertEqual(sorted(p.name for p in files[0].parent.iterdir()), sorted(p.name for p in files))

    def test_patch_game_fonts_rolls_back_when_a_later_file_is_locked(self):
        files = self._three_unity_files("locked")
        before = [p.read_bytes() for p in files]
        replace = os.replace
        logs = []

        def lock_last(src, dst):
            if dst == files[-1]:
                for i in (0, 1):
                    self.assertNotEqual(files[i].read_bytes(), before[i])
                raise PermissionError("locked Unity file")
            replace(src, dst)

        with mock.patch.object(game_fonts.os, "replace", side_effect=lock_last):
            with self.assertRaisesRegex(PermissionError, "locked Unity file"):
                game_fonts.patch_game_fonts(files, log=logs.append)
        self.assertEqual(logs, [])
        self.assertEqual([p.read_bytes() for p in files], before)
        self.assertCountEqual(files[0].parent.iterdir(), files)

    def test_failed_restore_keeps_backup_and_restores_remaining_files(self):
        files = self._three_unity_files("restore_failure")
        before = [p.read_bytes() for p in files]
        staged = []
        for path in files:
            temp = path.with_suffix(".fonts")
            temp.write_bytes(b"replacement")
            staged.append((temp, path))
        replace = os.replace

        def fail_install_and_restore(src, dst):
            if dst == files[2] or (dst == files[1] and src.suffix == ".bak"):
                raise PermissionError("file busy")
            replace(src, dst)

        with mock.patch.object(game_fonts.os, "replace", side_effect=fail_install_and_restore):
            with self.assertRaises(PermissionError) as caught:
                game_fonts._install_fonts(staged)
        self.assertEqual(files[0].read_bytes(), before[0])
        self.assertEqual(files[2].read_bytes(), before[2])
        backup, = files[1].parent.glob("*.fonts.bak")
        self.assertEqual(backup.read_bytes(), before[1])
        self.assertIn(str(backup), caught.exception.__notes__[0])


def game_font_files() -> dict[str, bytes]:
    """The three Android font files, each a Unity file with one small CFF font of the right name."""
    return {path: unity_file([(3, 128, font_object(g.name, cff_font({"A": 600, "Ж": 1000}, name=f"F{i}")))])
            for i, (path, g) in enumerate(zip(game_fonts.ANDROID_FONT_FILES, game_fonts.GAME_FONTS))}


class AndroidBuild(unittest.TestCase):
    def setUp(self):
        import assemble_apk
        self.assemble_apk = assemble_apk
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_apk_font_entries(self):
        apk = self.dir / "game.apk"
        with zipfile.ZipFile(apk, "w") as z:
            for name, data in game_font_files().items():
                z.writestr(name, data)
        before = apk.read_bytes()
        with zipfile.ZipFile(apk) as game:
            patched = self.assemble_apk.patch_font_entries(game, self.dir / "work", log=lambda m: None)
        self.assertEqual(sorted(patched), sorted(game_fonts.ANDROID_FONT_FILES))
        for name, path in patched.items():
            (font,) = game_fonts.read_fonts(path).values()
            self.assertTrue(has_mark(font), name)
        self.assertEqual(apk.read_bytes(), before)

    def test_missing_font_file_in_apk(self):
        apk = self.dir / "game.apk"
        with zipfile.ZipFile(apk, "w") as z:
            for name, data in list(game_font_files().items())[1:]:
                z.writestr(name, data)
        with zipfile.ZipFile(apk) as game, self.assertRaises(RuntimeError) as caught:
            self.assemble_apk.patch_font_entries(game, self.dir / "work", log=lambda m: None)
        self.assertIn("this game version is not supported", str(caught.exception))
        self.assertIn(game_fonts.ANDROID_FONT_FILES[0], str(caught.exception))

    def test_missing_font_file_on_disk(self):
        present = self.dir / "present"
        present.write_bytes(next(iter(game_font_files().values())))
        before = present.read_bytes()
        with self.assertRaises(RuntimeError) as caught:
            game_fonts.patch_game_fonts([present, self.dir / "absent"], log=lambda m: None)
        self.assertIn("this game version is not supported", str(caught.exception))
        self.assertIn("absent", str(caught.exception))
        self.assertEqual(present.read_bytes(), before)

    def test_assemble_adds_fonts_and_licence(self):
        a = self.assemble_apk
        apk, companion, out = self.dir / "game.apk", self.dir / "companion.apk", self.dir / "out.apk"
        with zipfile.ZipFile(apk, "w") as z:
            for name in ("AndroidManifest.xml", a.LIB, a.METADATA, a.SETTINGS, "resources.arsc"):
                z.writestr(name, b"x")
            z.writestr("classes.dex", b"dex\n035\0" + b"\0" * 104)
            for name, data in game_font_files().items():
                z.writestr(name, data)
        with zipfile.ZipFile(companion, "w") as z:
            z.writestr("classes.dex", b"dex")
            z.writestr("AndroidManifest.xml", b"m")
            z.writestr(a.build_info.VERSION_ENTRY, "2.8.1")
        work = self.dir / "patched"
        work.mkdir()
        (work / "lib").write_bytes(b"lib"); (work / "meta").write_bytes(b"meta")
        with mock.patch.object(a, "patch_game_files", lambda *args: (work / "lib", work / "meta")), \
                mock.patch.object(a, "patch_manifest", lambda *args, **options: (b"manifest", "Main")), \
                mock.patch.object(a, "patch_master", lambda data: data), \
                mock.patch.object(a, "patch_unity_connect", lambda data: data), \
                mock.patch.object(a.build_info, "check_companion", lambda c: None), \
                mock.patch.object(a.build_info, "describe", lambda *args, **options: {}):
            master = self.dir / "master.bin.e"
            master.write_bytes(b"master")
            a.assemble(apk, master, companion, out, log=lambda m: None)
        with zipfile.ZipFile(out) as z:
            for name in game_fonts.ANDROID_FONT_FILES:
                path = self.dir / "check"
                path.write_bytes(z.read(name))
                (font,) = game_fonts.read_fonts(path).values()
                self.assertTrue(has_mark(font), name)
            self.assertEqual(z.read("assets/lunar/NOTO_OFL.txt"), (game_fonts.NOTO / "OFL.txt").read_bytes())


INPUTS = Path(os.environ.get("BUNKER_INPUTS", Path(__file__).resolve().parents[2] / "inputs"))


@unittest.skipUnless((INPUTS / "game-3.7.1.apk").is_file() and (INPUTS / "game-3.7.1.ipa").is_file(),
                     "needs the game files (set BUNKER_INPUTS to the folder holding game-3.7.1.apk and .ipa)")
class RealGameFiles(unittest.TestCase):
    def test_real_game_files(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with zipfile.ZipFile(INPUTS / "game-3.7.1.apk") as apk:
            android = []
            for name in game_fonts.ANDROID_FONT_FILES:
                (work / Path(name).name).write_bytes(apk.read(name))
                android.append(work / Path(name).name)
        with zipfile.ZipFile(INPUTS / "game-3.7.1.ipa") as ipa:
            ios = work / "resources.assets"
            with ipa.open("Payload/NieR.app/" + game_fonts.IOS_FONT_FILE) as source, open(ios, "wb") as out:
                shutil.copyfileobj(source, out, 1 << 20)
        original = work / "resources.original"
        shutil.copyfile(ios, original)
        before = game_fonts.read_fonts(original)
        for files in (android, [ios]):
            started = time.time()
            game_fonts.patch_game_fonts(files, log=print)
            print("merged in", round(time.time() - started, 1), "s:", [f.name for f in files])
            fonts = {}
            for f in files:
                fonts.update(game_fonts.read_fonts(f))
            for g in game_fonts.GAME_FONTS:
                self.assertTrue(has_mark(fonts[g.name]), g.name)
        after = game_fonts.read_fonts(ios)
        self.assertEqual(len(after), len(before))
        for name, data in before.items():
            if name not in {g.name for g in game_fonts.GAME_FONTS}:
                self.assertEqual(after[name], data, name)
        old, old_offset = layout(original)
        new, new_offset = layout(ios)
        self.assertEqual([o[0] for o in old], [o[0] for o in new])
        fonts = {pid for pid, _, _, cls in old if cls == 128}
        with open(original, "rb") as a, open(ios, "rb") as b:
            for (pid, start, size, _), (_, start2, size2, _) in zip(old, new):
                if pid in fonts:
                    continue
                self.assertEqual(size, size2, pid)
                a.seek(old_offset + start); b.seek(new_offset + start2)
                self.assertEqual(a.read(size), b.read(size2), pid)


if __name__ == "__main__":
    unittest.main()
