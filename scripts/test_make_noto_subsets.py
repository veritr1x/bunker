"""Tests for make_noto_subsets.py: font codepoint subsets and committed files."""

import io
import json
import re
from pathlib import Path

import make_noto_subsets as subsets
import pytest
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

NOTO = Path(__file__).resolve().parents[1] / "fonts/noto"
UNIFIED = subsets.CJK_UNIFIED_OUT
LATIN = ("NotoSans-400.ttf", "NotoSans-600.ttf", "NotoSerif-400.ttf")
HAN = ("NotoSansSC-400.ttf", "NotoSansSC-600.ttf")
UNIFIED_NAMES = tuple(subsets.CJK_UNIFIED_OUTPUTS)


class TestCodepoints:
    def test_simplified_only(self):
        han = subsets.simplified_only()
        assert 0x7B80 in han  # 简
        assert 0x4EEC in han  # 们
        assert 0x65E5 not in han  # 日
        assert 0x6F22 not in han  # 漢
        assert all(0x4E00 <= c <= 0x9FFF for c in han)
        assert 2000 < len(han) < 4000, len(han)

    def test_replaced_codepoints(self):
        replaced = subsets.replaced_codepoints()
        for c in "żćğşệụάώЖї":
            assert ord(c) in replaced, c
        assert ord("A") not in replaced
        assert ord("é") not in replaced

    def test_gb2312_unified(self):
        unified = subsets.gb2312_unified()
        for c in "简们日国永—‘’“”…、。，《》！？":
            assert ord(c) in unified, c
        han = subsets.simplified_only()
        assert han < unified
        ideographs = [c for c in unified if 0x4E00 <= c <= 0x9FFF]
        assert len(ideographs) == 6763
        assert len(unified) == 6763 + len(subsets.CJK_FULLWIDTH_PUNCTUATION)
        assert set(subsets.CJK_UNIFIED_OUTPUTS) == {
            "NotoSansSC-Unified-600.ttf",
            "NotoSansSC-Unified-400.ttf",
            "NotoSerifSC-Unified-450.ttf",
            "NotoSerifSC-Unified-400.ttf",
        }
        # Isolated outside fonts/noto/ so default committed budgets and web/build_site.py stay untouched.
        assert subsets.CJK_UNIFIED_OUT != subsets.OUT
        assert not subsets.CJK_UNIFIED_OUT.is_relative_to(subsets.OUT)


class TestCommittedFiles:
    def test_committed_files_are_static_truetype(self):
        for name in LATIN + HAN:
            font = TTFont(NOTO / name)
            assert "glyf" in font, name
            for tag in ("CFF ", "fvar", "GSUB"):
                assert tag not in font, f"{name} {tag}"
            assert font["head"].unitsPerEm == 1000, name
        sources = json.loads((NOTO / "sources.json").read_text(encoding="utf-8"))
        assert re.search(r"^[0-9a-f]{40}$", sources["commit"])
        for entry in sources["files"].values():
            assert re.search(r"^[0-9a-f]{64}$", entry["sha256"])
        assert [tuple(r) for r in sources["ranges"]] == list(subsets.REPLACE_RANGES)

    def test_committed_coverage(self):
        replaced = subsets.replaced_codepoints()
        for name in LATIN:
            cmap = set(TTFont(NOTO / name).getBestCmap())
            assert cmap <= replaced, name
            for c in "żğệάЖ":
                assert ord(c) in cmap, f"{name} {c}"
        han = subsets.simplified_only()
        for name in HAN:
            cmap = set(TTFont(NOTO / name).getBestCmap())
            assert cmap <= han, name
            assert 0x7B80 in cmap
            assert len(cmap) > len(han) * 0.95, name
        total = 0
        for path in NOTO.glob("*.ttf"):
            assert path.stat().st_size < 1_500_000, path.name
            total += path.stat().st_size
        assert total < 4_000_000
        assert "SIL OPEN FONT LICENSE" in (NOTO / "OFL.txt").read_text(encoding="utf-8").upper()


def _fake_ttf(codepoints: set[int]) -> bytes:
    order = [".notdef"] + [f"u{c:04X}" for c in sorted(codepoints)]
    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder(order)
    builder.setupCharacterMap({c: f"u{c:04X}" for c in codepoints})
    glyphs, metrics = {}, {}
    for gname in order:
        pen = TTGlyphPen(None)
        pen.moveTo((10, 0))
        pen.lineTo((10, 700))
        pen.lineTo((900, 700))
        pen.lineTo((900, 0))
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


class TestUnifiedSubsets:
    def _assert_unified_directory(self, folder: Path, *, min_ideograph_ratio: float = 0.95):
        unified = subsets.gb2312_unified()
        ideograph_target = sum(1 for c in unified if 0x4E00 <= c <= 0x9FFF)
        total = 0
        for name in UNIFIED_NAMES:
            path = folder / name
            assert path.is_file(), name
            font = TTFont(path)
            assert "glyf" in font, name
            for tag in ("CFF ", "fvar", "GSUB"):
                assert tag not in font, f"{name} {tag}"
            assert font["head"].unitsPerEm == 1000, name
            cmap = set(font.getBestCmap())
            assert cmap <= unified, name
            for c in "简们日国永—‘’“”…、。，":
                assert ord(c) in cmap, f"{name} {c}"
            ideographs = sum(1 for c in cmap if 0x4E00 <= c <= 0x9FFF)
            assert ideographs >= int(ideograph_target * min_ideograph_ratio), name
            size = path.stat().st_size
            assert size < 5_000_000, name
            total += size
        assert total < 16_000_000
        sources = json.loads((folder / "sources.json").read_text(encoding="utf-8"))
        assert sources.get("mode") == "cjk-unified"
        assert re.search(r"^[0-9a-f]{40}$", sources["commit"])
        assert set(sources["files"]) == set(subsets.CJK_UNIFIED_UPSTREAM)
        for entry in sources["files"].values():
            assert re.search(r"^[0-9a-f]{64}$", entry["sha256"])
        assert "SIL OPEN FONT LICENSE" in (folder / "OFL.txt").read_text(encoding="utf-8").upper()

    def test_cjk_unified_cli_isolates_output_and_preserves_default_sources(self, tmp_path, monkeypatch):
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
            assert codepoints == subsets.gb2312_unified()
            out.write_bytes(fake_ttf_bytes)

        out_dir = tmp_path / "custom-unified"
        monkeypatch.setattr(subsets.urllib.request, "urlopen", fake_urlopen)
        monkeypatch.setattr(subsets, "_subset", fake_subset)
        subsets.main(["--cjk-unified", "--out-dir", str(out_dir)])
        self._assert_unified_directory(out_dir, min_ideograph_ratio=0.0)
        assert sorted(p.name for p in out_dir.iterdir()) == sorted([*UNIFIED_NAMES, "OFL.txt", "sources.json"])
        # Default fonts/noto/ and its sources.json must remain byte-for-byte untouched.
        assert (NOTO / "sources.json").read_bytes() == default_sources_before
        assert sorted(p.name for p in NOTO.iterdir()) == default_files_before

    @pytest.mark.skipif(
        not (UNIFIED.is_dir() and all((UNIFIED / n).is_file() for n in UNIFIED_NAMES)),
        reason="run scripts/make_noto_subsets.py --cjk-unified to validate generated unified fonts",
    )
    def test_generated_unified_files_when_present(self):
        self._assert_unified_directory(UNIFIED)
