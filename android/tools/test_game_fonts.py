"""Game font merging, Unity font objects and patching (game_fonts.py)."""

import io
import os
import shutil
import struct
import tempfile
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

import assemble_apk
import game_fonts
import pytest
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont


def cff_font(chars: dict[str, int], upem: int = 1000, name: str = "Test", y_range: tuple[int, int] | None = None) -> bytes:
    """A CFF (OTTO) font: one square per character, with the given advance widths."""
    y0, y1 = y_range if y_range is not None else (0, upem // 2)
    order = [".notdef"] + [f"uni{ord(c):04X}" for c in chars]
    builder = FontBuilder(upem, isTTF=False)
    builder.setupGlyphOrder(order)
    builder.setupCharacterMap({ord(c): f"uni{ord(c):04X}" for c in chars})
    strings, metrics = {}, {}
    for glyph, width in [(".notdef", upem // 2)] + [(f"uni{ord(c):04X}", w) for c, w in chars.items()]:
        pen = T2CharStringPen(width, None)
        pen.moveTo((10, y0))
        pen.lineTo((10, y1))
        pen.lineTo((width - 10, y1))
        pen.lineTo((width - 10, y0))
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


def ttf_font(chars: dict[str, int], upem: int = 1000, name: str = "TestTTF", y_range: tuple[int, int] | None = None) -> bytes:
    """A TrueType (glyf) font: one rectangle per character with the given advance widths and y_range."""
    y0, y1 = y_range if y_range is not None else (0, upem // 2)
    order = [".notdef"] + [f"uni{ord(c):04X}" for c in chars]
    builder = FontBuilder(upem, isTTF=True)
    builder.setupGlyphOrder(order)
    builder.setupCharacterMap({ord(c): f"uni{ord(c):04X}" for c in chars})
    glyphs, metrics = {}, {}
    for glyph, width in [(".notdef", upem // 2)] + [(f"uni{ord(c):04X}", w) for c, w in chars.items()]:
        pen = TTGlyphPen(None)
        pen.moveTo((10, y0))
        pen.lineTo((10, y1))
        pen.lineTo((width - 10, y1))
        pen.lineTo((width - 10, y0))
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
    font = font if isinstance(font, TTFont) else TTFont(io.BytesIO(font))
    glyphs = font.getGlyphSet()
    pen = BoundsPen(glyphs)
    glyphs[font.getBestCmap()[ord(char)]].draw(pen)
    return pen.bounds[3]


def has_mark(font: bytes) -> bool:
    return any(game_fonts.MARK in str(r) for r in TTFont(io.BytesIO(font))["name"].names)


@pytest.fixture(scope="class")
def merge_font_data():
    sans = game_fonts.noto("NotoSans-600.ttf")
    han = game_fonts.noto("NotoSansSC-600.ttf")
    merged = game_fonts.merge_font(cff_font({"A": 600, "Ж": 1000}), sans)
    return SimpleNamespace(sans=sans, han=han, merged=merged)


class TestMergeFont:
    def test_cff_becomes_truetype(self, merge_font_data):
        font = TTFont(io.BytesIO(merge_font_data.merged))
        assert "glyf" in font
        assert "CFF " not in font

    def test_replaced_letters_come_from_noto(self, merge_font_data):
        assert advance(merge_font_data.merged, "Ж") == advance(merge_font_data.sans, "Ж")
        assert advance(merge_font_data.merged, "Ж") != 1000
        assert advance(merge_font_data.merged, "A") == 600
        cmap = TTFont(io.BytesIO(merge_font_data.merged)).getBestCmap()
        for c in "żệά":
            assert ord(c) in cmap, c

    def test_noto_letters_take_the_game_letter_heights(self, merge_font_data):
        # Every square in the test font is 500 high: its capital (H) and x-height are 500.
        merged = game_fonts.merge_font(cff_font({"A": 600, "H": 700, "x": 500, "Ж": 1000}), merge_font_data.sans)
        cap, small = height(merge_font_data.sans, "Н"), height(merge_font_data.sans, "х")  # Noto's Cyrillic En and small ha
        assert height(merged, "Ж") == pytest.approx(500, abs=3)  # capital → the game's capital height
        assert height(merged, "х") == pytest.approx(500, abs=3)  # lowercase → the game's x-height
        assert height(merged, "Ğ") == pytest.approx(height(merge_font_data.sans, "Ğ") * 500 / cap, abs=3)  # accent kept in proportion
        assert height(merged, "ż") == pytest.approx(height(merge_font_data.sans, "ż") * 500 / small, abs=3)
        assert advance(merged, "Ж") == pytest.approx(advance(merge_font_data.sans, "Ж") * 500 / cap, abs=2)
        assert height(merged, "H") == 500  # the game's own letters stay

    def test_added_letters_only_fill_gaps(self, merge_font_data):
        merged = game_fonts.merge_font(cff_font({"A": 600, "简": 777}), merge_font_data.sans, merge_font_data.han)
        assert advance(merged, "简") == 777
        assert advance(merged, "们") == advance(merge_font_data.han, "们")

    def test_other_units_per_em(self, merge_font_data):
        merged = game_fonts.merge_font(cff_font({"A": 1200, "Ж": 2048}, upem=2048), merge_font_data.sans)
        assert TTFont(io.BytesIO(merged))["head"].unitsPerEm == 2048
        assert advance(merged, "Ж") == pytest.approx(advance(merge_font_data.sans, "Ж") * 2048 / 1000, abs=1)

    def test_merge_is_idempotent(self, merge_font_data):
        assert has_mark(merge_font_data.merged)
        assert game_fonts.merge_font(merge_font_data.merged, merge_font_data.sans) == merge_font_data.merged

    def test_layout_tables_dropped(self, merge_font_data):
        font = TTFont(io.BytesIO(merge_font_data.merged))
        for tag in ("GSUB", "GPOS", "vmtx", "VORG"):
            assert tag not in font, tag

    def test_line_metrics_stay_the_game_fonts(self, merge_font_data):
        # Noto's taller ascent/descent must not move the game's text (English included).
        game = cff_font({"A": 600, "Ж": 1000})
        before, after = TTFont(io.BytesIO(game)), TTFont(io.BytesIO(merge_font_data.merged))
        for table, fields in (
            ("hhea", ("ascent", "descent", "lineGap")),
            ("OS/2", ("sTypoAscender", "sTypoDescender", "sTypoLineGap", "usWinAscent", "usWinDescent")),
        ):
            for field in fields:
                assert getattr(after[table], field) == getattr(before[table], field), f"{table}.{field}"

    def test_game_glyph_kept_where_noto_has_none(self, merge_font_data):
        # U+03E2 (Coptic Ϣ) is in the replaced Greek range, but Noto Sans has no glyph for it.
        merged = game_fonts.merge_font(cff_font({"A": 600, "Ϣ": 555}), merge_font_data.sans)
        assert advance(merged, "Ϣ") == 555

    def test_default_replaces_punctuation_for_western_builds(self, merge_font_data):
        # Default global builds keep proportional Latin Noto punctuation so Western text
        # (e.g. English "isn’t", Italian "l’") never gets 1000-em Japanese full-width quotes.
        game = cff_font({"A": 600, "Ж": 1000, "—": 1000, "‘": 1000, "’": 1000, "“": 1000, "”": 1000, "…": 1000})
        merged = game_fonts.merge_font(game, merge_font_data.sans, merge_font_data.han)
        for ch in "—‘’“”…":
            assert advance(merged, ch) == advance(merge_font_data.sans, ch), ch
        assert advance(merged, "Ж") == advance(merge_font_data.sans, "Ж")

    def test_keep_cjk_punct_opt_in_preserves_fullwidth_punctuation(self, merge_font_data):
        # Opt-in --keep-cjk-punct preserves native full-width — ‘ ’ “ ” … in CJK fonts while still
        # replacing Cyrillic/Greek/Latin Extended, stays idempotent, and is not overwritten by default.
        game = cff_font({"A": 600, "Ж": 1000, "—": 1000, "‘": 1000, "’": 1000, "“": 1000, "”": 1000, "…": 1000})
        merged = game_fonts.merge_font(game, merge_font_data.sans, merge_font_data.han, keep_cjk_punct=True)
        for ch in "—‘’“”…":
            assert advance(merged, ch) == 1000, ch
        assert advance(merged, "Ж") == advance(merge_font_data.sans, "Ж")
        assert has_mark(merged)
        assert game_fonts._marked(TTFont(io.BytesIO(merged)), game_fonts.MARK_CJK_PUNCT)
        # Idempotent under --keep-cjk-punct and protected against accidental default re-patching.
        assert game_fonts.merge_font(merged, merge_font_data.sans, merge_font_data.han, keep_cjk_punct=True) == merged
        assert game_fonts.merge_font(merged, merge_font_data.sans, merge_font_data.han) == merged

    def test_keep_cjk_punct_rejects_default_patched_font(self, merge_font_data):
        # Default patching already stripped native CJK punctuation; --keep-cjk-punct cannot restore it.
        game = cff_font({"A": 600, "Ж": 1000, "’": 1000, "…": 1000})
        default_patched = game_fonts.merge_font(game, merge_font_data.sans, merge_font_data.han)
        with pytest.raises(RuntimeError) as caught:
            game_fonts.merge_font(default_patched, merge_font_data.sans, merge_font_data.han, keep_cjk_punct=True)
        assert "original unpatched" in str(caught.value)

    def test_cjk_punct_font_plans_keep_default_unchanged(self, merge_font_data):
        assert all(not g.keep_cjk_punct for g in game_fonts.GAME_FONTS)
        assert all(g.replace_cjk is None for g in game_fonts.GAME_FONTS)
        by_name = {g.name: g for g in game_fonts.cjk_punct_fonts()}
        assert by_name["FOT-RodinPro-DB"].keep_cjk_punct
        assert by_name["A-OTF-TalkingStd-Regular"].keep_cjk_punct
        assert not by_name["MPFBCalifornianText-Roman"].keep_cjk_punct

    def test_match_cjk_metrics_aligns_vertical_center(self, merge_font_data):
        # Synthetic CJK font centered at y=300 (0..600) shifted to match game center y=450 (+150).
        cjk = TTFont(io.BytesIO(ttf_font({"国": 1000, "永": 1000, "…": 1000}, y_range=(0, 600))))
        dy = game_fonts._match_cjk_metrics(cjk, 450.0)
        assert dy == 150.0
        for ch in "国永…":
            bounds = game_fonts._bounds(cjk, ch)
            assert (bounds[1], bounds[3]) == (150, 750), ch
            assert advance(cjk, ch) == 1000, ch

    def test_cjk_unified_replaces_existing_hanzi_and_aligns_baseline(self, merge_font_data):
        game = cff_font({"A": 600, "Ж": 1000, "国": 980, "永": 980, "…": 980}, y_range=(100, 900))  # center=500
        cjk_unified = ttf_font({"国": 1000, "永": 1000, "简": 1000, "…": 1000}, y_range=(0, 600))  # center=300
        merged = game_fonts.merge_font(game, merge_font_data.sans, None, keep_cjk_punct=True, replace_cjk=cjk_unified)
        assert has_mark(merged)
        assert game_fonts._marked(TTFont(io.BytesIO(merged)), game_fonts.MARK_CJK_UNIFIED)
        # Idempotent in unified mode and protected against accidental default / cjk-punct re-patching.
        assert game_fonts.merge_font(merged, merge_font_data.sans, None, keep_cjk_punct=True, replace_cjk=cjk_unified) == merged
        assert game_fonts.merge_font(merged, merge_font_data.sans, merge_font_data.han) == merged
        assert game_fonts.merge_font(merged, merge_font_data.sans, merge_font_data.han, keep_cjk_punct=True) == merged
        for ch in "国永简…":
            assert advance(merged, ch) == 1000, ch
            bounds = game_fonts._bounds(TTFont(io.BytesIO(merged)), ch)
            assert (bounds[1], bounds[3]) == (200, 800), ch  # shifted +200 -> center 500
        assert advance(merged, "A") == 600
        assert advance(merged, "Ж") == advance(merge_font_data.sans, "Ж")

    def test_cjk_unified_upgrades_default_patched_font_and_stays_idempotent(self, merge_font_data):
        # A font patched in default mode (MARK) must NOT be silently skipped when upgrading to replace_cjk.
        game = cff_font({"A": 600, "Ж": 1000, "国": 980, "永": 980, "…": 980, "“": 980}, y_range=(100, 900))
        default_patched = game_fonts.merge_font(game, merge_font_data.sans, merge_font_data.han)
        assert advance(default_patched, "…") == advance(merge_font_data.sans, "…")
        assert advance(default_patched, "国") == 980

        cjk_unified = ttf_font({"国": 1000, "永": 1000, "简": 1000, "…": 1000, "“": 1000}, y_range=(0, 600))
        upgraded = game_fonts.merge_font(
            default_patched,
            merge_font_data.sans,
            None,
            keep_cjk_punct=True,
            replace_cjk=cjk_unified,
        )
        assert upgraded != default_patched
        tt = TTFont(io.BytesIO(upgraded))
        assert game_fonts._marked(tt, game_fonts.MARK_CJK_UNIFIED)
        version = tt["name"].getDebugName(5) or ""
        assert version.count(game_fonts.MARK) == 1, version
        for ch in "国永简…“":
            assert advance(upgraded, ch) == 1000, ch
            bounds = game_fonts._bounds(tt, ch)
            assert (bounds[1], bounds[3]) == (200, 800), ch
        # Second unified pass is idempotent.
        assert game_fonts.merge_font(upgraded, merge_font_data.sans, None, keep_cjk_punct=True, replace_cjk=cjk_unified) == upgraded

    def test_cjk_unified_font_plans_and_missing_dir_error(self, merge_font_data):
        unified_serif = {g.name: g for g in game_fonts.cjk_unified_fonts(story_serif=True)}
        assert unified_serif["FOT-RodinPro-DB"].replace_cjk == "NotoSansSC-Unified-600.ttf"
        assert unified_serif["FOT-RodinPro-DB"].cjk_face == "sans"
        assert unified_serif["A-OTF-TalkingStd-Regular"].replace_cjk == "NotoSerifSC-Unified-450.ttf"
        assert unified_serif["A-OTF-TalkingStd-Regular"].cjk_face == "serif"
        assert unified_serif["MPFBCalifornianText-Roman"].replace_cjk == "NotoSerifSC-Unified-400.ttf"
        assert unified_serif["MPFBCalifornianText-Roman"].cjk_face == "serif"
        assert unified_serif["FOT-RodinPro-DB"].keep_cjk_punct
        assert unified_serif["A-OTF-TalkingStd-Regular"].keep_cjk_punct
        assert not unified_serif["MPFBCalifornianText-Roman"].keep_cjk_punct

        unified_sans = {g.name: g for g in game_fonts.cjk_unified_fonts(story_serif=False)}
        assert unified_sans["A-OTF-TalkingStd-Regular"].replace_cjk == "NotoSansSC-Unified-400.ttf"
        assert unified_sans["A-OTF-TalkingStd-Regular"].cjk_face == "sans"

        with tempfile.TemporaryDirectory() as empty, pytest.raises(FileNotFoundError) as caught:
            game_fonts.noto_cjk_unified("NotoSansSC-Unified-600.ttf", directory=Path(empty))
        assert "make_noto_subsets.py --cjk-unified" in str(caught.value)

    def test_cjk_unified_face_switch_rejected_and_same_face_idempotent(self, merge_font_data):
        game = cff_font({"A": 600, "Ж": 1000, "国": 980, "永": 980, "…": 980}, y_range=(100, 900))
        serif_cjk = ttf_font({"国": 1000, "永": 1000, "简": 1000, "…": 1000}, y_range=(0, 600))
        sans_cjk = ttf_font({"国": 920, "永": 920, "简": 920, "…": 920}, y_range=(0, 600))

        serif_merged = game_fonts.merge_font(
            game,
            merge_font_data.sans,
            None,
            keep_cjk_punct=True,
            replace_cjk=serif_cjk,
            cjk_face="serif",
        )
        assert game_fonts._marked(TTFont(io.BytesIO(serif_merged)), game_fonts.MARK_CJK_UNIFIED_SERIF)
        assert advance(serif_merged, "国") == 1000
        assert (
            game_fonts.merge_font(
                serif_merged,
                merge_font_data.sans,
                None,
                keep_cjk_punct=True,
                replace_cjk=serif_cjk,
                cjk_face="serif",
            )
            == serif_merged
        )
        assert game_fonts.merge_font(serif_merged, merge_font_data.sans, merge_font_data.han) == serif_merged
        assert game_fonts.merge_font(serif_merged, merge_font_data.sans, merge_font_data.han, keep_cjk_punct=True) == serif_merged
        with pytest.raises(RuntimeError) as caught:
            game_fonts.merge_font(
                serif_merged,
                merge_font_data.sans,
                None,
                keep_cjk_punct=True,
                replace_cjk=sans_cjk,
                cjk_face="sans",
            )
        assert "original unpatched" in str(caught.value)

        sans_merged = game_fonts.merge_font(
            game,
            merge_font_data.sans,
            None,
            keep_cjk_punct=True,
            replace_cjk=sans_cjk,
            cjk_face="sans",
        )
        assert game_fonts._marked(TTFont(io.BytesIO(sans_merged)), game_fonts.MARK_CJK_UNIFIED_SANS)
        assert advance(sans_merged, "国") == 920
        assert (
            game_fonts.merge_font(
                sans_merged,
                merge_font_data.sans,
                None,
                keep_cjk_punct=True,
                replace_cjk=sans_cjk,
                cjk_face="sans",
            )
            == sans_merged
        )
        assert game_fonts.merge_font(sans_merged, merge_font_data.sans, merge_font_data.han) == sans_merged
        assert game_fonts.merge_font(sans_merged, merge_font_data.sans, merge_font_data.han, keep_cjk_punct=True) == sans_merged
        with pytest.raises(RuntimeError) as caught:
            game_fonts.merge_font(
                sans_merged,
                merge_font_data.sans,
                None,
                keep_cjk_punct=True,
                replace_cjk=serif_cjk,
                cjk_face="serif",
            )
        assert "original unpatched" in str(caught.value)

        untagged_merged = game_fonts.merge_font(
            game,
            merge_font_data.sans,
            None,
            keep_cjk_punct=True,
            replace_cjk=serif_cjk,
        )
        for target_face, target_cjk in (("serif", serif_cjk), ("sans", sans_cjk)):
            with pytest.raises(RuntimeError) as caught:
                game_fonts.merge_font(
                    untagged_merged,
                    merge_font_data.sans,
                    None,
                    keep_cjk_punct=True,
                    replace_cjk=target_cjk,
                    cjk_face=target_face,
                )
            assert "original unpatched" in str(caught.value)

        with pytest.raises(ValueError, match="Unsupported cjk_face"):
            game_fonts.merge_font(game, merge_font_data.sans, None, replace_cjk=serif_cjk, cjk_face="mono")
        with pytest.raises(ValueError, match="cjk_face requires replace_cjk"):
            game_fonts.merge_font(game, merge_font_data.sans, None, cjk_face="serif")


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
    entries, body = [], bytearray()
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
    return game_fonts._layout(Path(path).open("rb"))


class TestUnityFiles:
    @pytest.fixture(autouse=True)
    def unity_files_environment(self):
        self._tmp = tempfile.TemporaryDirectory()
        try:
            self.dir = Path(self._tmp.name)
            self.font = cff_font({"A": 600})
            self.other = b"behaviour" * 3
            self.texture = b"texture!" * 5
            self.src = self.dir / "src"
            self.src.write_bytes(unity_file([(1, 114, self.other), (3, 128, font_object("X", self.font)), (7, 28, self.texture)]))
            yield
        finally:
            self._tmp.cleanup()

    def test_read_fonts(self):
        assert game_fonts.read_fonts(self.src) == {"X": self.font}

    def test_replace_font_keeps_other_objects(self):
        new = cff_font({"A": 600, "B": 700, "C": 800})
        dst = self.dir / "dst"
        game_fonts.replace_fonts(self.src, dst, {"X": new})
        assert game_fonts.read_fonts(dst) == {"X": new}
        data = dst.read_bytes()
        objects, data_offset = layout(dst)
        bodies = {path_id: data[data_offset + start : data_offset + start + size] for path_id, start, size, _ in objects}
        assert bodies[1] == self.other
        assert bodies[7] == self.texture
        assert bodies[3].endswith(b"\x01\x02\x03\x04")
        assert all(start % 8 == 0 for _, start, _, _ in objects)
        assert struct.unpack(">I", data[4:8])[0] == len(data)

    def test_replace_streams_other_objects(self, monkeypatch):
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
        with monkeypatch.context() as m:
            m.setattr(game_fonts, "open", limited_open, raising=False)
            game_fonts.replace_fonts(self.src, dst, {"X": cff_font({"A": 600, "B": 700})})
        objects, data_offset = layout(dst)
        start, size = next((s, n) for p, s, n, _ in objects if p == 1)
        assert dst.read_bytes()[data_offset + start : data_offset + start + size] == big

    def test_unsupported_format(self):
        for version, big in ((22, False), (21, True)):
            self.src.write_bytes(unity_file([(3, 128, font_object("X", self.font))], version=version, big_endian=big))
            with pytest.raises(game_fonts.UnityFileError):
                game_fonts.read_fonts(self.src)

    def test_unknown_font_name(self):
        with pytest.raises(game_fonts.UnityFileError):
            game_fonts.replace_fonts(self.src, self.dir / "dst", {"Y": self.font})

    def test_missing_font_is_an_error(self):
        before = self.src.read_bytes()
        with pytest.raises(RuntimeError) as caught:
            game_fonts.patch_game_fonts([self.src], log=lambda m: None)
        assert "FOT-RodinPro-DB" in str(caught.value)
        assert self.src.read_bytes() == before

    def test_patch_game_fonts_in_place(self):
        fonts = [
            (i + 2, 128, font_object(g.name, cff_font({"A": 600, "Ж": 1000}, name=f"F{i}"))) for i, g in enumerate(game_fonts.GAME_FONTS)
        ]
        self.src.write_bytes(unity_file([(1, 114, self.other), *fonts]))
        lines = []
        game_fonts.patch_game_fonts([self.src], log=lines.append)
        found = game_fonts.read_fonts(self.src)
        for g in game_fonts.GAME_FONTS:
            assert has_mark(found[g.name]), g.name
        assert "Fonts: added letters to FOT-RodinPro-DB" in lines
        once = self.src.read_bytes()
        game_fonts.patch_game_fonts([self.src], log=lambda m: None)
        assert self.src.read_bytes() == once

    def test_patch_game_fonts_keep_cjk_punct_in_place(self):
        fonts = [
            (i + 2, 128, font_object(g.name, cff_font({"A": 600, "Ж": 1000, "“": 1000, "…": 1000}, name=f"F{i}")))
            for i, g in enumerate(game_fonts.GAME_FONTS)
        ]
        self.src.write_bytes(unity_file([(1, 114, self.other), *fonts]))
        game_fonts.patch_game_fonts([self.src], log=lambda m: None, keep_cjk_punct=True)
        found = game_fonts.read_fonts(self.src)
        assert advance(found["FOT-RodinPro-DB"], "“") == 1000
        assert advance(found["A-OTF-TalkingStd-Regular"], "…") == 1000
        serif = game_fonts.noto("NotoSerif-400.ttf")
        assert advance(found["MPFBCalifornianText-Roman"], "“") == advance(serif, "“")
        once = self.src.read_bytes()
        game_fonts.patch_game_fonts([self.src], log=lambda m: None, keep_cjk_punct=True)
        assert self.src.read_bytes() == once

    def test_patch_game_fonts_default_then_upgrade_to_cjk_unified(self):
        fonts = [
            (
                i + 2,
                128,
                font_object(g.name, cff_font({"A": 600, "Ж": 1000, "国": 980, "永": 980, "…": 980}, name=f"F{i}", y_range=(100, 900))),
            )
            for i, g in enumerate(game_fonts.GAME_FONTS)
        ]
        self.src.write_bytes(unity_file([(1, 114, self.other), *fonts]))
        game_fonts.patch_game_fonts([self.src], log=lambda m: None)

        cjk_dir = self.dir / "unified"
        cjk_dir.mkdir()
        synth = ttf_font({"国": 1000, "永": 1000, "简": 1000, "…": 1000}, y_range=(0, 600))
        for fname in ("NotoSansSC-Unified-600.ttf", "NotoSerifSC-Unified-450.ttf", "NotoSerifSC-Unified-400.ttf"):
            (cjk_dir / fname).write_bytes(synth)

        lines = []
        game_fonts.patch_game_fonts([self.src], log=lines.append, cjk_unified=True, cjk_dir=cjk_dir)
        assert "Fonts: added letters to FOT-RodinPro-DB" in lines
        found = game_fonts.read_fonts(self.src)
        expected_marks = {
            "FOT-RodinPro-DB": game_fonts.MARK_CJK_UNIFIED_SANS,
            "A-OTF-TalkingStd-Regular": game_fonts.MARK_CJK_UNIFIED_SERIF,
            "MPFBCalifornianText-Roman": game_fonts.MARK_CJK_UNIFIED_SERIF,
        }
        for name, expected_mark in expected_marks.items():
            assert game_fonts._marked(TTFont(io.BytesIO(found[name])), expected_mark), name
        assert advance(found["FOT-RodinPro-DB"], "国") == 1000
        assert advance(found["FOT-RodinPro-DB"], "…") == 1000
        once = self.src.read_bytes()
        game_fonts.patch_game_fonts([self.src], log=lambda m: None, cjk_unified=True, cjk_dir=cjk_dir)
        assert self.src.read_bytes() == once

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
        (cjk_dir / "NotoSansSC-Unified-600.ttf").write_bytes(ttf_font({"国": 1000, "永": 1000, "简": 1000, "…": 1000}, y_range=(0, 600)))
        (cjk_dir / "NotoSerifSC-Unified-450.ttf").write_bytes(ttf_font({"国": 1000, "永": 1000, "简": 1000, "…": 1000}, y_range=(0, 600)))
        (cjk_dir / "NotoSansSC-Unified-400.ttf").write_bytes(ttf_font({"国": 920, "永": 920, "简": 920, "…": 920}, y_range=(0, 600)))
        (cjk_dir / "NotoSerifSC-Unified-400.ttf").write_bytes(ttf_font({"国": 1000, "永": 1000, "简": 1000, "…": 1000}, y_range=(0, 600)))

        # Serif build -> same-mode rerun idempotent -> switching to sans raises and leaves every byte intact.
        serif_files = self._three_unity_files("serif_build")
        game_fonts.patch_game_fonts(serif_files, log=lambda m: None, cjk_unified=True, story_serif=True, cjk_dir=cjk_dir)
        talking = game_fonts.read_fonts(serif_files[1])["A-OTF-TalkingStd-Regular"]
        assert advance(talking, "国") == 1000
        assert game_fonts._marked(TTFont(io.BytesIO(talking)), game_fonts.MARK_CJK_UNIFIED_SERIF)
        serif_snapshot = [p.read_bytes() for p in serif_files]

        game_fonts.patch_game_fonts(serif_files, log=lambda m: None, cjk_unified=True, story_serif=True, cjk_dir=cjk_dir)
        assert [p.read_bytes() for p in serif_files] == serif_snapshot

        with pytest.raises(RuntimeError) as caught:
            game_fonts.patch_game_fonts(serif_files, log=lambda m: None, cjk_unified=True, story_serif=False, cjk_dir=cjk_dir)
        assert "original unpatched" in str(caught.value)
        assert [p.read_bytes() for p in serif_files] == serif_snapshot
        assert sorted(p.name for p in serif_files[0].parent.iterdir()) == sorted(p.name for p in serif_files)

        # Fresh sans build -> same-mode rerun idempotent -> switching to serif raises and leaves every byte intact.
        sans_files = self._three_unity_files("sans_build")
        game_fonts.patch_game_fonts(sans_files, log=lambda m: None, cjk_unified=True, story_serif=False, cjk_dir=cjk_dir)
        talking_sans = game_fonts.read_fonts(sans_files[1])["A-OTF-TalkingStd-Regular"]
        assert advance(talking_sans, "国") == 920
        assert game_fonts._marked(TTFont(io.BytesIO(talking_sans)), game_fonts.MARK_CJK_UNIFIED_SANS)
        sans_snapshot = [p.read_bytes() for p in sans_files]

        game_fonts.patch_game_fonts(sans_files, log=lambda m: None, cjk_unified=True, story_serif=False, cjk_dir=cjk_dir)
        assert [p.read_bytes() for p in sans_files] == sans_snapshot

        with pytest.raises(RuntimeError) as caught:
            game_fonts.patch_game_fonts(sans_files, log=lambda m: None, cjk_unified=True, story_serif=True, cjk_dir=cjk_dir)
        assert "original unpatched" in str(caught.value)
        assert [p.read_bytes() for p in sans_files] == sans_snapshot
        assert sorted(p.name for p in sans_files[0].parent.iterdir()) == sorted(p.name for p in sans_files)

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
            with pytest.raises(FileNotFoundError) as caught:
                game_fonts.patch_game_fonts(
                    files,
                    log=logs.append,
                    cjk_unified=True,
                    story_serif=story_serif,
                    cjk_dir=partial_dir,
                )
            assert missing_name in str(caught.value)
            assert logs == []
            assert [p.read_bytes() for p in files] == before
            assert sorted(p.name for p in files[0].parent.iterdir()) == sorted(p.name for p in files)

    def test_patch_game_fonts_staging_failure_cleans_up_and_leaves_all_files_intact(self, monkeypatch):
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
        with monkeypatch.context() as m:
            m.setattr(game_fonts, "replace_fonts", fail_on_second)
            with pytest.raises(OSError, match="simulated staging write failure") as caught:
                game_fonts.patch_game_fonts(files, log=logs.append)
        assert "simulated staging write failure" in str(caught.value)
        assert logs == []
        assert [p.read_bytes() for p in files] == before
        assert sorted(p.name for p in files[0].parent.iterdir()) == sorted(p.name for p in files)

    def test_patch_game_fonts_rolls_back_when_a_later_file_is_locked(self, monkeypatch):
        files = self._three_unity_files("locked")
        before = [p.read_bytes() for p in files]
        replace = os.replace
        logs = []

        def lock_last(src, dst):
            if dst == files[-1]:
                for i in (0, 1):
                    assert files[i].read_bytes() != before[i]
                raise PermissionError("locked Unity file")
            replace(src, dst)

        with monkeypatch.context() as m:
            m.setattr(game_fonts.os, "replace", lock_last)
            with pytest.raises(PermissionError, match="locked Unity file"):
                game_fonts.patch_game_fonts(files, log=logs.append)
        assert logs == []
        assert [p.read_bytes() for p in files] == before
        assert sorted(p.name for p in files[0].parent.iterdir()) == sorted(p.name for p in files)

    def test_failed_restore_keeps_backup_and_restores_remaining_files(self, monkeypatch):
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

        with monkeypatch.context() as m:
            m.setattr(game_fonts.os, "replace", fail_install_and_restore)
            with pytest.raises(PermissionError) as caught:
                game_fonts._install_fonts(staged)
        assert files[0].read_bytes() == before[0]
        assert files[2].read_bytes() == before[2]
        (backup,) = files[1].parent.glob("*.fonts.bak")
        assert backup.read_bytes() == before[1]
        assert str(backup) in caught.value.__notes__[0]


def game_font_files() -> dict[str, bytes]:
    """The three Android font files, each a Unity file with one small CFF font of the right name."""
    return {
        path: unity_file([(3, 128, font_object(g.name, cff_font({"A": 600, "Ж": 1000}, name=f"F{i}")))])
        for i, (path, g) in enumerate(zip(game_fonts.ANDROID_FONT_FILES, game_fonts.GAME_FONTS, strict=False))
    }


class TestAndroidBuild:
    @pytest.fixture(autouse=True)
    def android_build_environment(self):
        self.assemble_apk = assemble_apk
        self._tmp = tempfile.TemporaryDirectory()
        try:
            self.dir = Path(self._tmp.name)
            yield
        finally:
            self._tmp.cleanup()

    def test_apk_font_entries(self):
        apk = self.dir / "game.apk"
        with zipfile.ZipFile(apk, "w") as z:
            for name, data in game_font_files().items():
                z.writestr(name, data)
        before = apk.read_bytes()
        with zipfile.ZipFile(apk) as game:
            patched = self.assemble_apk.patch_font_entries(game, self.dir / "work", log=lambda m: None)
        assert sorted(patched) == sorted(game_fonts.ANDROID_FONT_FILES)
        for name, path in patched.items():
            (font,) = game_fonts.read_fonts(path).values()
            assert has_mark(font), name
        assert apk.read_bytes() == before

    def test_missing_font_file_in_apk(self):
        apk = self.dir / "game.apk"
        with zipfile.ZipFile(apk, "w") as z:
            for name, data in list(game_font_files().items())[1:]:
                z.writestr(name, data)
        with zipfile.ZipFile(apk) as game, pytest.raises(RuntimeError) as caught:
            self.assemble_apk.patch_font_entries(game, self.dir / "work", log=lambda m: None)
        assert "this game version is not supported" in str(caught.value)
        assert game_fonts.ANDROID_FONT_FILES[0] in str(caught.value)

    def test_missing_font_file_on_disk(self):
        present = self.dir / "present"
        present.write_bytes(next(iter(game_font_files().values())))
        before = present.read_bytes()
        with pytest.raises(RuntimeError) as caught:
            game_fonts.patch_game_fonts([present, self.dir / "absent"], log=lambda m: None)
        assert "this game version is not supported" in str(caught.value)
        assert "absent" in str(caught.value)
        assert present.read_bytes() == before

    def test_assemble_adds_fonts_and_licence(self, monkeypatch):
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
        (work / "lib").write_bytes(b"lib")
        (work / "meta").write_bytes(b"meta")
        with monkeypatch.context() as m:
            m.setattr(a, "patch_game_files", lambda *args: (work / "lib", work / "meta"))
            m.setattr(a, "patch_manifest", lambda *args, **options: (b"manifest", "Main"))
            m.setattr(a, "patch_master", lambda data: data)
            m.setattr(a, "patch_unity_connect", lambda data: data)
            m.setattr(a.build_info, "check_companion", lambda c: None)
            m.setattr(a.build_info, "describe", lambda *args, **options: {})
            master = self.dir / "master.bin.e"
            master.write_bytes(b"master")
            a.assemble(apk, master, companion, out, log=lambda m: None)
        with zipfile.ZipFile(out) as z:
            for name in game_fonts.ANDROID_FONT_FILES:
                path = self.dir / "check"
                path.write_bytes(z.read(name))
                (font,) = game_fonts.read_fonts(path).values()
                assert has_mark(font), name
            assert z.read("assets/lunar/NOTO_OFL.txt") == (game_fonts.NOTO / "OFL.txt").read_bytes()


INPUTS = Path(os.environ.get("BUNKER_INPUTS", Path(__file__).resolve().parents[2] / "inputs"))


@pytest.mark.skipif(
    not ((INPUTS / "game-3.7.1.apk").is_file() and (INPUTS / "game-3.7.1.ipa").is_file()),
    reason="needs the game files (set BUNKER_INPUTS to the folder holding game-3.7.1.apk and .ipa)",
)
class TestRealGameFiles:
    def test_real_game_files(self, tmp_path):
        work = tmp_path
        with zipfile.ZipFile(INPUTS / "game-3.7.1.apk") as apk:
            android = []
            for name in game_fonts.ANDROID_FONT_FILES:
                (work / Path(name).name).write_bytes(apk.read(name))
                android.append(work / Path(name).name)
        with zipfile.ZipFile(INPUTS / "game-3.7.1.ipa") as ipa:
            ios = work / "resources.assets"
            with ipa.open("Payload/NieR.app/" + game_fonts.IOS_FONT_FILE) as source, ios.open("wb") as out:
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
                assert has_mark(fonts[g.name]), g.name
        after = game_fonts.read_fonts(ios)
        assert len(after) == len(before)
        for name, data in before.items():
            if name not in {g.name for g in game_fonts.GAME_FONTS}:
                assert after[name] == data, name
        old, old_offset = layout(original)
        new, new_offset = layout(ios)
        assert [o[0] for o in old] == [o[0] for o in new]
        fonts = {pid for pid, _, _, cls in old if cls == 128}
        with original.open("rb") as a, ios.open("rb") as b:
            for (pid, start, size, _), (_, start2, size2, _) in zip(old, new, strict=False):
                if pid in fonts:
                    continue
                assert size == size2, pid
                a.seek(old_offset + start)
                b.seek(new_offset + start2)
                assert a.read(size) == b.read(size2), pid
