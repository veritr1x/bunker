#!/usr/bin/env python3
"""Add the letters the game's fonts lack, from the Noto subsets in fonts/noto/.

The game draws text only with its own fonts (it falls back among them, never to
the phone's). Rodin (menus), Talking (story) and Californian (English menus)
get Latin Extended, Vietnamese, Greek and Cyrillic from Noto, replacing the
game's full-width Cyrillic and Greek, and Rodin and Talking get the Simplified
Chinese characters Japanese does not use. Only fontTools is used, so this also
runs in the browser builder (Pyodide).
"""
import io
import json
import logging
import os
import re
import shutil
import struct
import tempfile
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[2]
NOTO = ROOT / "fonts/noto"
NOTO_CJK_UNIFIED = ROOT / "fonts/noto-cjk-unified"
MARK = "Bunker letters 1"
MARK_CJK_PUNCT = f"{MARK} (cjk-punct)"
MARK_CJK_UNIFIED = f"{MARK} (cjk-unified)"
MARK_CJK_UNIFIED_SERIF = f"{MARK} (cjk-unified-serif)"
MARK_CJK_UNIFIED_SANS = f"{MARK} (cjk-unified-sans)"
_UNIFIED_MARKS = frozenset((MARK_CJK_UNIFIED, MARK_CJK_UNIFIED_SERIF, MARK_CJK_UNIFIED_SANS))
_MARK_RE = re.compile(rf"{re.escape(MARK)}(?: \([^)]*\))?")
# Tables the game's text system does not use; layout tables cannot be merged across these fonts.
DROP = ("GSUB", "GPOS", "GDEF", "BASE", "vhea", "vmtx", "VORG", "kern", "JSTF", "MATH", "DSIG", "STAT",
        "HVAR", "MVAR", "meta")
# Punctuation inside Latin REPLACE_RANGES (0x2010..0x2027) that native CJK game fonts
# (Rodin/Talking) draw full-width (1000 em) and vertically centered: — ‘ ’ “ ” …
# Kept on proportional Latin Noto by default to avoid 1000-em spacing regressions in
# Western text (e.g. English "isn’t", Italian "l’"); opt in via --keep-cjk-punct for CJK builds.
CJK_PUNCTUATION = frozenset((0x2014, 0x2018, 0x2019, 0x201C, 0x201D, 0x2026))
CJK_METRIC_SAMPLES = ("国", "永")


class GameFont(NamedTuple):
    name: str  # the Unity Font object's m_Name
    replace: str  # Noto file whose letters in the replaced ranges win over the game's
    add: str | None  # Noto file that only fills characters the game lacks
    keep_cjk_punct: bool = False  # keep native full-width — ‘ ’ “ ” … instead of Latin Noto glyphs
    replace_cjk: str | None = None  # optional unified Noto CJK file replacing game CJK glyphs
    cjk_face: str | None = None  # face tag for replace_cjk ("serif" or "sans")


GAME_FONTS = (
    GameFont("FOT-RodinPro-DB", "NotoSans-600.ttf", "NotoSansSC-600.ttf"),
    GameFont("A-OTF-TalkingStd-Regular", "NotoSans-400.ttf", "NotoSansSC-400.ttf"),
    GameFont("MPFBCalifornianText-Roman", "NotoSerif-400.ttf", None),
)


def cjk_punct_fonts() -> tuple[GameFont, ...]:
    """GameFont plan preserving native full-width CJK punctuation (— ‘ ’ “ ” …) in CJK fonts."""
    return tuple(g._replace(keep_cjk_punct=g.add is not None) for g in GAME_FONTS)


def cjk_unified_fonts(*, story_serif: bool = True) -> tuple[GameFont, ...]:
    """GameFont plan for unified Simplified Chinese builds (all GB2312 hanzi + CJK punctuation).

    Replaces menu hanzi and punctuation with Noto Sans SC, and story dialogue + English serif
    menu hanzi with Noto Serif SC (or Noto Sans SC for story when story_serif=False).
    """
    story_cjk = "NotoSerifSC-Unified-450.ttf" if story_serif else "NotoSansSC-Unified-400.ttf"
    story_face = "serif" if story_serif else "sans"
    return (
        GameFont("FOT-RodinPro-DB", "NotoSans-600.ttf", None, keep_cjk_punct=True,
                 replace_cjk="NotoSansSC-Unified-600.ttf", cjk_face="sans"),
        GameFont("A-OTF-TalkingStd-Regular", "NotoSans-400.ttf", None, keep_cjk_punct=True,
                 replace_cjk=story_cjk, cjk_face=story_face),
        GameFont("MPFBCalifornianText-Roman", "NotoSerif-400.ttf", None, keep_cjk_punct=False,
                 replace_cjk="NotoSerifSC-Unified-400.ttf", cjk_face="serif"),
    )


def noto(name: str) -> bytes:
    return (NOTO / name).read_bytes()


def noto_cjk_unified(name: str, *, directory: Path | None = None) -> bytes:
    folder = directory if directory is not None else NOTO_CJK_UNIFIED
    path = folder / name
    if not path.is_file():
        raise FileNotFoundError(
            f"Missing unified CJK subset {path}; generate it with: "
            f"uv run python scripts/make_noto_subsets.py --cjk-unified"
        )
    return path.read_bytes()


def _replace_ranges(*, keep_cjk_punct: bool = False) -> frozenset[int]:
    ranges = json.loads((NOTO / "sources.json").read_text())["ranges"]
    codepoints = frozenset(c for first, last in ranges for c in range(first, last + 1))
    return codepoints - CJK_PUNCTUATION if keep_cjk_punct else codepoints


def _open(data: bytes):
    from fontTools.ttLib import TTFont
    return TTFont(io.BytesIO(data))


def _bytes(font) -> bytes:
    out = io.BytesIO()
    font.save(out)
    return out.getvalue()


def _marked(font, mark: str = MARK) -> bool:
    return "name" in font and any(mark in str(record) for record in font["name"].names)


def _font_marks(font) -> set[str]:
    if "name" not in font:
        return set()
    marks = set()
    for record in font["name"].names:
        marks.update(_MARK_RE.findall(str(record)))
    return marks


def _to_glyf(font):
    """CFF outlines to TrueType ones (as fontTools' otf2ttf snippet), for fonts the merger can combine."""
    from fontTools.pens.cu2quPen import Cu2QuPen
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.ttLib import newTable

    if "glyf" in font:
        return font
    order = font.getGlyphOrder()
    glyph_set = font.getGlyphSet()
    glyphs = {}
    for name in order:
        pen = TTGlyphPen(glyph_set)
        glyph_set[name].draw(Cu2QuPen(pen, max_err=1.0, reverse_direction=True))
        glyphs[name] = pen.glyph()
    font["loca"] = newTable("loca")
    font["glyf"] = glyf = newTable("glyf")
    glyf.glyphOrder = order
    glyf.glyphs = glyphs
    del font["CFF "]
    font["maxp"] = maxp = newTable("maxp")
    maxp.tableVersion = 0x00010000
    for attr in ("maxZones", "maxTwilightPoints", "maxStorage", "maxFunctionDefs", "maxInstructionDefs",
                 "maxStackElements", "maxSizeOfInstructions", "maxComponentElements", "maxPoints", "maxContours",
                 "maxCompositePoints", "maxCompositeContours", "maxComponentDepth"):
        setattr(maxp, attr, 0)
    maxp.maxZones = 1
    font["head"].glyphDataFormat = 0
    font["post"].formatType = 3.0
    font.sfntVersion = "\x00\x01\x00\x00"
    return font


def _bounds(font, char: str) -> tuple[float, float, float, float] | None:
    """The bounding box (xMin, yMin, xMax, yMax) of a character's outline, or None if the font lacks it."""
    from fontTools.pens.boundsPen import BoundsPen

    name = font.getBestCmap().get(ord(char))
    if name is None:
        return None
    glyphs = font.getGlyphSet()
    pen = BoundsPen(glyphs)
    glyphs[name].draw(pen)
    return pen.bounds


def _top(font, char: str) -> float | None:
    """The top of a character's outline, or None if the font lacks it."""
    bounds = _bounds(font, char)
    return bounds[3] if bounds else None


def _cjk_vertical_center(font, samples: tuple[str, ...] = CJK_METRIC_SAMPLES) -> float | None:
    """Average vertical center (yMin + yMax) / 2 of reference CJK ideographs, or None if none exist."""
    centers = []
    for char in samples:
        bounds = _bounds(font, char)
        if bounds:
            centers.append((bounds[1] + bounds[3]) / 2.0)
    return sum(centers) / len(centers) if centers else None


def _match_cjk_metrics(font, game_center: float, *, samples: tuple[str, ...] = CJK_METRIC_SAMPLES) -> float:
    """Vertically shifts CJK glyphs so their optical center aligns with the game font's CJK center.

    Returns the vertical shift (dy) applied in font units.
    """
    from fontTools.pens.recordingPen import DecomposingRecordingPen
    from fontTools.pens.transformPen import TransformPen
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    noto_center = _cjk_vertical_center(font, samples)
    if noto_center is None:
        return 0.0
    dy = round(game_center - noto_center)
    if dy == 0:
        return 0.0
    glyphs = font.getGlyphSet()
    shifted = {}
    for name in font.getGlyphOrder():
        if name == ".notdef":
            continue
        recording = DecomposingRecordingPen(glyphs)
        glyphs[name].draw(recording)
        pen = TTGlyphPen(None)
        recording.replay(TransformPen(pen, (1, 0, 0, 1, 0, dy)))
        shifted[name] = pen.glyph()
    glyf = font["glyf"]
    for name, glyph in shifted.items():
        glyf[name] = glyph
        glyph.recalcBounds(glyf)
    return float(dy)


def _letter_heights(font, capital: str, small: str) -> tuple[float, float] | None:
    """A font's capital and x-height, measured on two letters."""
    cap, x = _top(font, capital), _top(font, small)
    return (cap, x) if cap and x else None


def _match_heights(font, game: tuple[float, float]) -> None:
    """Scales each Noto letter so capitals reach the game font's capital height and lowercase its x-height.

    Noto's letters differ in size from each game font's (Californian's are smaller, Rodin's larger),
    so added letters would look too big or too small beside the game's own. Accented letters are
    decomposed first, so the accent scales with its letter."""
    import unicodedata
    from fontTools.pens.recordingPen import DecomposingRecordingPen
    from fontTools.pens.transformPen import TransformPen
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    noto = _letter_heights(font, "Н", "х")  # Cyrillic En and small ha: the subsets have no Latin H, x
    if not noto:
        return
    capital, lowercase = game[0] / noto[0], game[1] / noto[1]
    factors = {}
    for code, name in font.getBestCmap().items():
        factors.setdefault(name, lowercase if unicodedata.category(chr(code)) == "Ll" else capital)
    glyphs = font.getGlyphSet()
    scaled = {}
    for name in font.getGlyphOrder():
        factor = factors.get(name, capital)
        recording = DecomposingRecordingPen(glyphs)
        glyphs[name].draw(recording)
        pen = TTGlyphPen(None)
        recording.replay(TransformPen(pen, (factor, 0, 0, factor, 0, 0)))
        scaled[name] = (pen.glyph(), factor)
    glyf, hmtx = font["glyf"], font["hmtx"]
    for name, (glyph, factor) in scaled.items():
        glyf[name] = glyph
        glyph.recalcBounds(glyf)
        hmtx[name] = (round(hmtx[name][0] * factor), getattr(glyph, "xMin", 0))


def _cut(data: bytes, codepoints: set[int], units_per_em: int, heights: tuple[float, float] | None = None,
         cjk_center: float | None = None):
    """The Noto font reduced to codepoints and scaled to the game font's units per em (and letter heights)."""
    from fontTools import subset
    from fontTools.ttLib.scaleUpem import scale_upem

    font = _open(data)
    for tag in DROP:
        if tag in font:
            del font[tag]
    options = subset.Options()
    options.layout_features = []
    options.notdef_outline = True
    options.name_IDs = []
    subsetter = subset.Subsetter(options)
    subsetter.populate(unicodes=codepoints)
    subsetter.subset(font)
    if font["head"].unitsPerEm != units_per_em:
        scale_upem(font, units_per_em)
    if heights:
        _match_heights(font, heights)
    if cjk_center is not None:
        _match_cjk_metrics(font, cjk_center)
    return io.BytesIO(_bytes(font))


def merge_font(game: bytes, replace: bytes, add: bytes | None = None, *,
               keep_cjk_punct: bool = False, replace_cjk: bytes | None = None,
               cjk_face: str | None = None) -> bytes:
    """game with replace's letters in the replaced ranges and add's letters it lacks, as TrueType.

    When keep_cjk_punct is True, U+2014/2018/2019/201C/201D/2026 stay out of Latin replacement.
    When replace_cjk is given, its CJK glyphs and punctuation replace the game font's own
    (aligned to the game font's CJK vertical center via _match_cjk_metrics). A font carrying the
    target mode's marker is returned unchanged; default-marked fonts can still upgrade to
    replace_cjk, while switching between unified faces (e.g. serif <-> sans) is rejected so callers
    rebuild from original unpatched game fonts."""
    from fontTools.merge import Merger

    font = _open(game)
    if replace_cjk is not None:
        if cjk_face is None:
            target_mark = MARK_CJK_UNIFIED
        elif cjk_face == "serif":
            target_mark = MARK_CJK_UNIFIED_SERIF
        elif cjk_face == "sans":
            target_mark = MARK_CJK_UNIFIED_SANS
        else:
            raise ValueError(f"Unsupported cjk_face {cjk_face!r}; expected 'serif' or 'sans'")
    else:
        if cjk_face is not None:
            raise ValueError("cjk_face requires replace_cjk")
        target_mark = MARK_CJK_PUNCT if keep_cjk_punct else MARK

    existing = _font_marks(font)
    if target_mark in existing:
        return game
    if target_mark == MARK and existing:
        return game
    if target_mark == MARK_CJK_PUNCT:
        if existing & _UNIFIED_MARKS:
            return game
        if MARK in existing:
            raise RuntimeError(
                "Font already carries default Bunker letters (native CJK punctuation was replaced); "
                "run --keep-cjk-punct on the original unpatched game font"
            )
    if target_mark in _UNIFIED_MARKS:
        existing_unified = sorted(existing & _UNIFIED_MARKS)
        if existing_unified:
            raise RuntimeError(
                f"Font already carries {existing_unified[0]}; cannot switch to {target_mark} in place — "
                "run on the original unpatched game font"
            )
    for tag in DROP:
        if tag in font:
            del font[tag]
    font = _to_glyf(font)
    units = font["head"].unitsPerEm
    # Only what Noto really has replaces the game's glyphs: a gap in Noto never loses a game letter.
    replaced = set(_open(replace).getBestCmap()) & _replace_ranges(keep_cjk_punct=keep_cjk_punct)
    cjk_replaced = set(_open(replace_cjk).getBestCmap()) - replaced if replace_cjk is not None else set()
    cjk_center = _cjk_vertical_center(font) if cjk_replaced else None
    drop_from_game = replaced | cjk_replaced
    for table in font["cmap"].tables:
        if hasattr(table, "cmap"):
            for code in [c for c in table.cmap if c in drop_from_game]:
                del table.cmap[code]
    have = set(font.getBestCmap())
    # Chinese characters (add) keep their size: they fill the same square as the game's Japanese ones.
    pieces = [io.BytesIO(_bytes(font)), _cut(replace, replaced, units, _letter_heights(font, "H", "x"))]
    if cjk_replaced:
        pieces.append(_cut(replace_cjk, cjk_replaced, units, cjk_center=cjk_center))
    if add is not None:
        missing = set(_open(add).getBestCmap()) - have - drop_from_game
        if missing:
            pieces.append(_cut(add, missing, units))
    # The merger warns about the game fonts' old Mac cmap subtables, which it drops; the game does not use them.
    quiet = logging.getLogger("fontTools.merge")
    level = quiet.level
    quiet.setLevel(logging.ERROR)
    try:
        merged = Merger().merge(pieces)
    finally:
        quiet.setLevel(level)
    # The merger takes the tallest ascent and deepest descent of all fonts; keep the game's, so text
    # (English included) sits and spaces exactly as before.
    for table, fields in (("hhea", ("ascent", "descent", "lineGap")),
                          ("OS/2", ("sTypoAscender", "sTypoDescender", "sTypoLineGap", "usWinAscent", "usWinDescent"))):
        if table in font and table in merged:
            for field in fields:
                setattr(merged[table], field, getattr(font[table], field))
    name = merged["name"]
    version = re.sub(rf"(?:;\s*)?{re.escape(MARK)}(?: \([^)]*\))?", "", name.getDebugName(5) or "").strip()
    name.setName(f"{version}; {target_mark}" if version else target_mark, 5, 3, 1, 0x409)
    return _bytes(merged)


# The game's Unity files holding these fonts: on Android one file per font, on iOS all in one.
ANDROID_FONT_FILES = (
    "assets/bin/Data/6f937efa0660c47f59d5215d276b1cbb",  # FOT-RodinPro-DB
    "assets/bin/Data/7089ac60979c94824ac549baab08cfa7",  # A-OTF-TalkingStd-Regular
    "assets/bin/Data/36ba8c21aaa354fd383f16a4f04ff719",  # MPFBCalifornianText-Roman
)
IOS_FONT_FILE = "Data/resources.assets"
FONT_CLASS = 128
CHUNK = 1 << 20
SFNT_TAGS = (b"OTTO", b"\0\1\0\0", b"true")


class UnityFileError(RuntimeError):
    pass


class _Object(NamedTuple):
    path_id: int
    start: int  # from the data offset
    size: int
    class_id: int
    entry: int  # where its object table entry is in the file


def _parse(handle):
    """The metadata (everything before the objects) and the objects of a serialized file, format 21."""
    header = handle.read(20)
    if len(header) < 20:
        raise UnityFileError("Not a Unity serialized file")
    _, _, version, data_offset = struct.unpack(">IIII", header[:16])
    if version != 21:
        raise UnityFileError(f"Unsupported Unity serialized file format {version}")
    if header[16] != 0:
        raise UnityFileError("Unsupported big-endian Unity serialized file")
    meta = header + _read_exactly(handle, data_offset - 20)
    try:
        p = meta.index(0, 20) + 1 + 4  # Unity version, target platform
        type_tree = meta[p] != 0
        p += 1
        classes = []
        (count,) = struct.unpack_from("<i", meta, p); p += 4
        for _ in range(count):
            (class_id,) = struct.unpack_from("<i", meta, p); p += 4 + 1 + 2
            if class_id == 114:
                p += 16
            p += 16
            if type_tree:
                nodes, strings = struct.unpack_from("<ii", meta, p); p += 8 + nodes * 32 + strings
                (deps,) = struct.unpack_from("<i", meta, p); p += 4 + deps * 4
            classes.append(class_id)
        (count,) = struct.unpack_from("<i", meta, p); p += 4
        objects = []
        for _ in range(count):
            p = (p + 3) & ~3
            path_id, start, size, index = struct.unpack_from("<qIIi", meta, p)
            objects.append(_Object(path_id, start, size, classes[index], p + 8))
            p += 20
    except (struct.error, ValueError, IndexError) as error:
        raise UnityFileError(f"Damaged Unity serialized file ({error})") from None
    return bytearray(meta), objects, data_offset


def _layout(handle):
    """(path id, start, size, class id) of each object, and the data offset."""
    with handle:
        _, objects, data_offset = _parse(handle)
    return [(o.path_id, o.start, o.size, o.class_id) for o in objects], data_offset


def _read_exactly(handle, size: int) -> bytes:
    data = bytearray()
    while len(data) < size:
        chunk = handle.read(min(CHUNK, size - len(data)))
        if not chunk:
            raise UnityFileError("Unity serialized file ends early")
        data += chunk
    return bytes(data)


def _font_span(body: bytes) -> tuple[str, int, int] | None:
    """m_Name, and where m_FontData's font starts and how long it is (None: a Font without data)."""
    (length,) = struct.unpack_from("<i", body, 0)
    name = body[4:4 + length].decode("utf-8", "replace")
    i = (4 + length + 3) & ~3
    while i + 8 <= len(body):
        (size,) = struct.unpack_from("<i", body, i)
        start = i + 4
        if size >= 12 and start + size <= len(body) and body[start:start + 4] in SFNT_TAGS:
            (tables,) = struct.unpack_from(">H", body, start + 4)
            directory = body[start + 12:start + 12 + tables * 16]
            if tables and len(directory) == tables * 16 and all(
                    offset + length <= size for offset, length in
                    (struct.unpack_from(">II", directory, k * 16 + 8) for k in range(tables))):
                return name, start, size
        i += 4
    return name, -1, 0


def _font_objects(handle, objects, data_offset):
    """name → (object, body) of every Font object with data."""
    found = {}
    for o in objects:
        if o.class_id != FONT_CLASS:
            continue
        handle.seek(data_offset + o.start)
        body = _read_exactly(handle, o.size)
        name, start, size = _font_span(body)
        if size:
            found[name] = (o, body, start, size)
    return found


def read_fonts(path: Path) -> dict[str, bytes]:
    """m_Name → font file of every Font object in a Unity serialized file."""
    with open(path, "rb") as handle:
        _, objects, data_offset = _parse(handle)
        return {name: body[start:start + size]
                for name, (_, body, start, size) in _font_objects(handle, objects, data_offset).items()}


def replace_fonts(src: Path, dst: Path, fonts: dict[str, bytes]) -> None:
    """Writes dst: src with these Fonts' data replaced; every other object is copied unchanged."""
    with open(src, "rb") as source:
        meta, objects, data_offset = _parse(source)
        found = _font_objects(source, objects, data_offset)
        unknown = sorted(set(fonts) - set(found))
        if unknown:
            raise UnityFileError(f"No font {', '.join(unknown)} in {Path(src).name}")
        bodies = {}
        for name, data in fonts.items():
            o, body, start, size = found[name]
            rest = (start + size + 3) & ~3
            piece = struct.pack("<i", len(data)) + data
            piece += b"\0" * ((-len(piece)) % 4)
            bodies[o.path_id] = body[:start - 4] + piece + body[rest:]
        with open(dst, "wb") as out:
            out.write(meta)
            position = 0
            for o in sorted(objects, key=lambda o: o.start):
                padding = (-position) % 8
                out.write(b"\0" * padding)
                position += padding
                if o.path_id in bodies:
                    body = bodies[o.path_id]
                    out.write(body)
                    size = len(body)
                else:
                    source.seek(data_offset + o.start)
                    left = size = o.size
                    while left:
                        chunk = source.read(min(CHUNK, left))
                        if not chunk:
                            raise UnityFileError("Unity serialized file ends early")
                        out.write(chunk)
                        left -= len(chunk)
                struct.pack_into("<II", meta, o.entry, position, size)
                position += size
            struct.pack_into(">I", meta, 4, data_offset + position)
            out.seek(0)
            out.write(meta)


def _font_plan(*, keep_cjk_punct: bool = False, cjk_unified: bool = False,
               story_serif: bool = True) -> tuple[GameFont, ...]:
    if cjk_unified:
        return cjk_unified_fonts(story_serif=story_serif)
    if keep_cjk_punct:
        return cjk_punct_fonts()
    return GAME_FONTS


def _load_subsets(font_specs: tuple[GameFont, ...], *,
                  cjk_dir: Path | None = None) -> dict[str, tuple[bytes, bytes | None, bytes | None]]:
    """Preflight and load every Noto subset required by font_specs before modifying any files."""
    loaded = {}
    for g in font_specs:
        replace_data = noto(g.replace)
        add_data = noto(g.add) if g.add else None
        cjk_data = noto_cjk_unified(g.replace_cjk, directory=cjk_dir) if g.replace_cjk else None
        loaded[g.name] = (replace_data, add_data, cjk_data)
    return loaded


def _font_temp(path: Path, suffix: str) -> Path:
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=suffix)
    os.close(fd)
    return Path(name)


def _install_fonts(staged: list[tuple[Path, Path]]) -> None:
    """Restore earlier files if a later replacement fails, e.g. a locked Unity file."""
    backups: list[tuple[Path, Path]] = []
    installed = 0
    retained = set()
    try:
        # The last replace is atomic on its own. In particular, don't copy
        # the entire iOS resources.assets for a single-file patch.
        for _, path in staged[:-1]:
            backup = _font_temp(path, ".fonts.bak")
            backups.append((backup, path))
            shutil.copy2(path, backup)
        for temporary, path in staged:
            os.replace(temporary, path)
            installed += 1
    except BaseException as error:
        for backup, path in reversed(backups[:installed]):
            try:
                os.replace(backup, path)
            except OSError as rollback_error:
                # Keep trying the other files and leave the original recoverable.
                retained.add(backup)
                error.add_note(f"Could not restore {path} from {backup}: {rollback_error}")
        raise
    finally:
        for backup, _ in backups:
            if backup not in retained:
                backup.unlink(missing_ok=True)


def patch_game_fonts(paths: list[Path], log=print, *, keep_cjk_punct: bool = False,
                     cjk_unified: bool = False, story_serif: bool = True,
                     cjk_dir: Path | None = None) -> None:
    """Adds the letters to the GAME_FONTS found in these Unity files, in place."""
    font_specs = _font_plan(keep_cjk_punct=keep_cjk_punct, cjk_unified=cjk_unified, story_serif=story_serif)
    resolved_paths = [Path(path) for path in paths]
    for path in resolved_paths:
        if not path.is_file():
            raise RuntimeError(f"The game's font file {path.name} is missing; this game version is not supported")
    plans = []
    for path in resolved_paths:
        fonts = read_fonts(path)
        plans.append((path, {g: fonts[g.name] for g in font_specs if g.name in fonts}))
    found = {g.name for _, wanted in plans for g in wanted}
    for g in font_specs:
        if g.name not in found:
            raise RuntimeError(f"The game's font {g.name} was not found; this game version is not supported")
    subsets = _load_subsets(font_specs, cjk_dir=cjk_dir)
    updates: list[tuple[Path, dict[str, bytes]]] = []
    pending_logs: list[str] = []
    for path, wanted in plans:
        changed = {}
        for g, data in wanted.items():
            replace_data, add_data, cjk_data = subsets[g.name]
            merged = merge_font(
                data,
                replace_data,
                add_data,
                keep_cjk_punct=g.keep_cjk_punct,
                replace_cjk=cjk_data,
                cjk_face=g.cjk_face,
            )
            if merged != data:
                changed[g.name] = merged
                pending_logs.append(f"Fonts: added letters to {g.name}")
            else:
                pending_logs.append(f"Fonts: {g.name} already has the letters")
        if changed:
            updates.append((path, changed))
    staged: list[tuple[Path, Path]] = []
    try:
        for path, changed in updates:
            temporary = _font_temp(path, ".fonts")
            staged.append((temporary, path))
            replace_fonts(path, temporary, changed)
        _install_fonts(staged)
    finally:
        for temporary, _ in staged:
            temporary.unlink(missing_ok=True)
    for message in pending_logs:
        log(message)


def coverage(apk: Path, *, keep_cjk_punct: bool = False, cjk_unified: bool = False,
             story_serif: bool = True, cjk_dir: Path | None = None) -> dict:
    """The characters the game can show once the letters are added: every game font's characters together."""
    import zipfile

    font_specs = _font_plan(keep_cjk_punct=keep_cjk_punct, cjk_unified=cjk_unified, story_serif=story_serif)
    subsets = _load_subsets(font_specs, cjk_dir=cjk_dir)
    plans = {g.name: g for g in font_specs}
    shown, names = set(), []
    with zipfile.ZipFile(apk) as game, tempfile.TemporaryDirectory() as work:
        for name in sorted(game.namelist()):
            if not re.fullmatch(r"assets/bin/Data/[0-9a-f]{32}", name):
                continue
            path = Path(work) / "file"
            with game.open(name) as source, open(path, "wb") as out:
                shutil.copyfileobj(source, out, CHUNK)
            try:
                fonts = read_fonts(path)
            except (UnityFileError, struct.error, ValueError):
                continue  # not a serialized file of this format: no fonts there
            for font_name, data in fonts.items():
                g = plans.get(font_name)
                if g:
                    replace_data, add_data, cjk_data = subsets[g.name]
                    data = merge_font(
                        data,
                        replace_data,
                        add_data,
                        keep_cjk_punct=g.keep_cjk_punct,
                        replace_cjk=cjk_data,
                        cjk_face=g.cjk_face,
                    )
                shown |= set(_open(data).getBestCmap())
                names.append(font_name)
    missing = set(plans) - set(names)
    if missing:
        raise RuntimeError(f"The game's fonts {', '.join(sorted(missing))} were not found in {Path(apk).name}")
    ranges = []
    for c in sorted(shown):
        if ranges and ranges[-1][1] == c - 1:
            ranges[-1][1] = c
        else:
            ranges.append([c, c])
    return {"apk": Path(apk).name, "fonts": sorted(names), "ranges": ranges}


def main(argv=None):
    import argparse

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("coverage", help="write the characters the game can show (fonts/coverage.json), "
                                                   "which scripts/check_translations.py checks translations against")
    command.add_argument("--apk", type=Path, required=True, help="the game APK")
    command.add_argument("--out", type=Path, default=ROOT / "fonts/coverage.json")
    command.add_argument("--keep-cjk-punct", action="store_true",
                         help="preserve native full-width — ‘ ’ “ ” … in CJK game fonts (Rodin/Talking)")
    command.add_argument("--cjk-unified", action="store_true",
                         help="use unified Simplified Chinese subsets (NotoSansSC / NotoSerifSC)")
    command.add_argument("--story-sans", action="store_true",
                         help="with --cjk-unified, use NotoSansSC instead of NotoSerifSC for story dialogue")
    command.add_argument("--cjk-dir", type=Path,
                         help="directory holding --cjk-unified subsets (default: fonts/noto-cjk-unified/)")
    patch_cmd = commands.add_parser(
        "patch",
        help="patch Unity font files in place (recommended to run on original unpatched game fonts)",
    )
    patch_cmd.add_argument("paths", type=Path, nargs="+", help="Unity serialized files containing the game fonts")
    patch_cmd.add_argument("--keep-cjk-punct", action="store_true",
                           help="preserve native full-width — ‘ ’ “ ” … in CJK game fonts (Rodin/Talking)")
    patch_cmd.add_argument("--cjk-unified", action="store_true",
                           help="use unified Simplified Chinese subsets (NotoSansSC / NotoSerifSC); "
                                "building from original unpatched game fonts is recommended")
    patch_cmd.add_argument("--story-sans", action="store_true",
                           help="with --cjk-unified, use NotoSansSC instead of NotoSerifSC for story dialogue")
    patch_cmd.add_argument("--cjk-dir", type=Path,
                           help="directory holding --cjk-unified subsets (default: fonts/noto-cjk-unified/)")
    args = parser.parse_args(argv)
    if args.command == "patch":
        patch_game_fonts(
            args.paths,
            keep_cjk_punct=args.keep_cjk_punct,
            cjk_unified=args.cjk_unified,
            story_serif=not args.story_sans,
            cjk_dir=args.cjk_dir,
        )
        return
    result = coverage(
        args.apk,
        keep_cjk_punct=args.keep_cjk_punct,
        cjk_unified=args.cjk_unified,
        story_serif=not args.story_sans,
        cjk_dir=args.cjk_dir,
    )
    lines = ",\n  ".join(json.dumps(r) for r in result["ranges"])
    args.out.write_text(f'{{"apk": {json.dumps(result["apk"])},\n "fonts": {json.dumps(result["fonts"])},\n'
                        f' "ranges": [\n  {lines}\n ]}}\n')
    print(f"{args.out}: {sum(b - a + 1 for a, b in result['ranges'])} characters in {len(result['fonts'])} fonts")


if __name__ == "__main__":
    main()
