import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

import make_noto_subsets as subsets

NOTO = Path(__file__).resolve().parents[1] / "fonts/noto"
UNIFIED = subsets.CJK_UNIFIED_OUT
LATIN = ("NotoSans-400.ttf", "NotoSans-600.ttf", "NotoSerif-400.ttf")
HAN = ("NotoSansSC-400.ttf", "NotoSansSC-600.ttf")
UNIFIED_NAMES = tuple(subsets.CJK_UNIFIED_OUTPUTS)


class Codepoints(unittest.TestCase):
    def test_simplified_only(self):
        han = subsets.simplified_only()
        self.assertIn(0x7B80, han)  # 简
        self.assertIn(0x4EEC, han)  # 们
        self.assertNotIn(0x65E5, han)  # 日
        self.assertNotIn(0x6F22, han)  # 漢
        self.assertTrue(all(0x4E00 <= c <= 0x9FFF for c in han))
        self.assertTrue(2000 < len(han) < 4000, len(han))

    def test_replaced_codepoints(self):
        replaced = subsets.replaced_codepoints()
        for c in "żćğşệụάώЖї":
            self.assertIn(ord(c), replaced, c)
        self.assertNotIn(ord("A"), replaced)
        self.assertNotIn(ord("é"), replaced)

    def test_gb2312_unified(self):
        unified = subsets.gb2312_unified()
        for c in "简们日国永—‘’“”…、。，《》！？":
            self.assertIn(ord(c), unified, c)
        han = subsets.simplified_only()
        self.assertTrue(han < unified)
        ideographs = [c for c in unified if 0x4E00 <= c <= 0x9FFF]
        self.assertEqual(len(ideographs), 6763)
        self.assertEqual(len(unified), 6763 + len(subsets.CJK_FULLWIDTH_PUNCTUATION))
        self.assertEqual(
            set(subsets.CJK_UNIFIED_OUTPUTS),
            {
                "NotoSansSC-Unified-600.ttf",
                "NotoSansSC-Unified-400.ttf",
                "NotoSerifSC-Unified-450.ttf",
                "NotoSerifSC-Unified-400.ttf",
            },
        )
        # Isolated outside fonts/noto/ so default committed budgets and web/build_site.py stay untouched.
        self.assertNotEqual(subsets.CJK_UNIFIED_OUT, subsets.OUT)
        self.assertFalse(subsets.CJK_UNIFIED_OUT.is_relative_to(subsets.OUT))


class CommittedFiles(unittest.TestCase):
    def test_committed_files_are_static_truetype(self):
        for name in LATIN + HAN:
            font = TTFont(NOTO / name)
            self.assertIn("glyf", font, name)
            for tag in ("CFF ", "fvar", "GSUB"):
                self.assertNotIn(tag, font, f"{name} {tag}")
            self.assertEqual(font["head"].unitsPerEm, 1000, name)
        sources = json.loads((NOTO / "sources.json").read_text())
        self.assertRegex(sources["commit"], r"^[0-9a-f]{40}$")
        for entry in sources["files"].values():
            self.assertRegex(entry["sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual([tuple(r) for r in sources["ranges"]], list(subsets.REPLACE_RANGES))

    def test_committed_coverage(self):
        replaced = subsets.replaced_codepoints()
        for name in LATIN:
            cmap = set(TTFont(NOTO / name).getBestCmap())
            self.assertTrue(cmap <= replaced, name)
            for c in "żğệάЖ":
                self.assertIn(ord(c), cmap, f"{name} {c}")
        han = subsets.simplified_only()
        for name in HAN:
            cmap = set(TTFont(NOTO / name).getBestCmap())
            self.assertTrue(cmap <= han, name)
            self.assertIn(0x7B80, cmap)
            self.assertGreater(len(cmap), len(han) * 0.95, name)
        total = 0
        for path in NOTO.glob("*.ttf"):
            self.assertLess(path.stat().st_size, 1_500_000, path.name)
            total += path.stat().st_size
        self.assertLess(total, 4_000_000)
        self.assertIn("SIL OPEN FONT LICENSE", (NOTO / "OFL.txt").read_text().upper())


def _fake_ttf(codepoints: set[int]) -> bytes:
    order = [".notdef"] + [f"u{c:04X}" for c in sorted(codepoints)]
    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder(order)
    builder.setupCharacterMap({c: f"u{c:04X}" for c in codepoints})
    glyphs, metrics = {}, {}
    for gname in order:
        pen = TTGlyphPen(None)
        pen.moveTo((10, 0)); pen.lineTo((10, 700)); pen.lineTo((900, 700)); pen.lineTo((900, 0))
        pen.closePath()
        glyphs[gname] = pen.glyph()
        metrics[gname] = (1000, 10)
    builder.setupGlyf(glyphs)
    builder.setupHorizontalMetrics(metrics)
    builder.setupHorizontalHeader(ascent=880, descent=-120)
    builder.setupNameTable({"familyName": "TestUnified", "styleName": "Regular"})
    builder.setupOS2()
    builder.setupPost()
    buf = io.BytesIO()
    builder.save(buf)
    return buf.getvalue()


class UnifiedSubsets(unittest.TestCase):
    def _assert_unified_directory(self, folder: Path, *, min_ideograph_ratio: float = 0.95):
        unified = subsets.gb2312_unified()
        ideograph_target = sum(1 for c in unified if 0x4E00 <= c <= 0x9FFF)
        total = 0
        for name in UNIFIED_NAMES:
            path = folder / name
            self.assertTrue(path.is_file(), name)
            font = TTFont(path)
            self.assertIn("glyf", font, name)
            for tag in ("CFF ", "fvar", "GSUB"):
                self.assertNotIn(tag, font, f"{name} {tag}")
            self.assertEqual(font["head"].unitsPerEm, 1000, name)
            cmap = set(font.getBestCmap())
            self.assertTrue(cmap <= unified, name)
            for c in "简们日国永—‘’“”…、。，":
                self.assertIn(ord(c), cmap, f"{name} {c}")
            ideographs = sum(1 for c in cmap if 0x4E00 <= c <= 0x9FFF)
            self.assertGreaterEqual(ideographs, int(ideograph_target * min_ideograph_ratio), name)
            size = path.stat().st_size
            self.assertLess(size, 5_000_000, name)
            total += size
        self.assertLess(total, 16_000_000)
        sources = json.loads((folder / "sources.json").read_text())
        self.assertEqual(sources.get("mode"), "cjk-unified")
        self.assertRegex(sources["commit"], r"^[0-9a-f]{40}$")
        self.assertEqual(set(sources["files"]), set(subsets.CJK_UNIFIED_UPSTREAM))
        for entry in sources["files"].values():
            self.assertRegex(entry["sha256"], r"^[0-9a-f]{64}$")
        self.assertIn("SIL OPEN FONT LICENSE", (folder / "OFL.txt").read_text().upper())

    def test_cjk_unified_cli_isolates_output_and_preserves_default_sources(self):
        default_sources_before = (NOTO / "sources.json").read_bytes()
        default_files_before = sorted(p.name for p in NOTO.iterdir())
        sample_cps = set(subsets.CJK_FULLWIDTH_PUNCTUATION) | {ord(c) for c in "简们日国永"}
        fake_ttf_bytes = _fake_ttf(sample_cps)

        class FakeResponse:
            def __init__(self, payload: bytes):
                self._payload = payload

            def read(self):
                return self._payload

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        def fake_urlopen(url: str):
            if url.endswith("OFL.txt"):
                return FakeResponse(b"SIL Open Font License 1.1\n")
            return FakeResponse(b"fake-upstream-ttf")

        def fake_subset(source, weight, codepoints, out):
            self.assertEqual(codepoints, subsets.gb2312_unified())
            out.write_bytes(fake_ttf_bytes)

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "custom-unified"
            with mock.patch.object(subsets.urllib.request, "urlopen", side_effect=fake_urlopen), \
                    mock.patch.object(subsets, "_subset", side_effect=fake_subset):
                subsets.main(["--cjk-unified", "--out-dir", str(out_dir)])
            self._assert_unified_directory(out_dir, min_ideograph_ratio=0.0)
            self.assertEqual(
                sorted(p.name for p in out_dir.iterdir()),
                sorted([*UNIFIED_NAMES, "OFL.txt", "sources.json"]),
            )
        # Default fonts/noto/ and its sources.json must remain byte-for-byte untouched.
        self.assertEqual((NOTO / "sources.json").read_bytes(), default_sources_before)
        self.assertEqual(sorted(p.name for p in NOTO.iterdir()), default_files_before)

    @unittest.skipUnless(UNIFIED.is_dir() and all((UNIFIED / n).is_file() for n in UNIFIED_NAMES),
                         "run scripts/make_noto_subsets.py --cjk-unified to validate generated unified fonts")
    def test_generated_unified_files_when_present(self):
        self._assert_unified_directory(UNIFIED)


if __name__ == "__main__":
    unittest.main()
