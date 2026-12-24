#!/usr/bin/env python3
"""Make the Noto font subsets in fonts/noto/ that the builders merge into the game's fonts.

  make_noto_subsets.py [--commit SHA] [--cjk-unified] [--out-dir DIR]

Downloads Noto Sans, Noto Serif and Noto Sans SC (SIL Open Font License 1.1)
from github.com/google/fonts at a pinned commit (the one fonts/noto/sources.json
names, or --commit), makes static instances at the weights the game's fonts
need, and keeps only the letters the builders add:

- Latin Extended, Vietnamese, Greek (with accents), Cyrillic, some punctuation
  (REPLACE_RANGES): these replace the game's own glyphs, so Cyrillic and Greek
  get normal widths;
- the Simplified Chinese characters Japanese does not use (simplified_only());
- optionally (--cjk-unified), full GB2312 + CJK full-width punctuation subsets
  from Noto Sans SC and Noto Serif SC written to a separate directory
  (fonts/noto-cjk-unified/ by default, leaving fonts/noto/ untouched).
"""

import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "fonts/noto"
CJK_UNIFIED_OUT = ROOT / "fonts/noto-cjk-unified"
REPLACE_RANGES = (
    (0x0100, 0x024F),  # Latin Extended-A and -B
    (0x0300, 0x036F),  # combining accents
    (0x0370, 0x03FF),  # Greek
    (0x0400, 0x052F),  # Cyrillic and its supplement
    (0x1E00, 0x1EFF),  # Latin Extended Additional (Vietnamese)
    (0x1F00, 0x1FFF),  # Greek Extended
    (0x2010, 0x2027),  # dashes, quotes, ellipsis
)
CJK_PUNCTUATION = frozenset((0x2014, 0x2018, 0x2019, 0x201C, 0x201D, 0x2026))
CJK_FULLWIDTH_PUNCTUATION = frozenset(
    (
        *CJK_PUNCTUATION,
        0x3001,
        0x3002,  # 、 。
        *range(0x3008, 0x3012),  # 〈 〉 《 》 「 」 『 』 【 】
        0xFF01,
        0xFF08,
        0xFF09,
        0xFF0C,
        0xFF1A,
        0xFF1B,
        0xFF1F,
        0xFF5E,  # ！ （ ） ， ： ； ？ ～
    )
)
UPSTREAM = {
    "NotoSans": "ofl/notosans/NotoSans[wdth,wght].ttf",
    "NotoSerif": "ofl/notoserif/NotoSerif[wdth,wght].ttf",
    "NotoSansSC": "ofl/notosanssc/NotoSansSC[wght].ttf",
    "OFL.txt": "ofl/notosans/OFL.txt",
}
CJK_UNIFIED_UPSTREAM = {
    "NotoSansSC": UPSTREAM["NotoSansSC"],
    "NotoSerifSC": "ofl/notoserifsc/NotoSerifSC[wght].ttf",
    "OFL.txt": UPSTREAM["OFL.txt"],
}
# file written: (upstream font, weight, codepoints)
OUTPUTS = {
    "NotoSans-400.ttf": ("NotoSans", 400, "replaced"),
    "NotoSans-600.ttf": ("NotoSans", 600, "replaced"),
    "NotoSerif-400.ttf": ("NotoSerif", 400, "replaced"),
    "NotoSansSC-400.ttf": ("NotoSansSC", 400, "simplified"),
    "NotoSansSC-600.ttf": ("NotoSansSC", 600, "simplified"),
}
CJK_UNIFIED_OUTPUTS = {
    "NotoSansSC-Unified-600.ttf": ("NotoSansSC", 600, "cjk_unified"),
    "NotoSansSC-Unified-400.ttf": ("NotoSansSC", 400, "cjk_unified"),
    "NotoSerifSC-Unified-450.ttf": ("NotoSerifSC", 450, "cjk_unified"),
    "NotoSerifSC-Unified-400.ttf": ("NotoSerifSC", 400, "cjk_unified"),
}
DROP = (
    "GSUB",
    "GPOS",
    "GDEF",
    "BASE",
    "vhea",
    "vmtx",
    "VORG",
    "kern",
    "JSTF",
    "MATH",
    "DSIG",
    "STAT",
    "HVAR",
    "MVAR",
    "meta",
    "fvar",
    "gvar",
    "avar",
    "cvar",
)


def replaced_codepoints() -> frozenset[int]:
    """The codepoints whose glyphs come from Noto in place of the game's."""
    return frozenset(c for first, last in REPLACE_RANGES for c in range(first, last + 1))


def _encodes(char: str, codec: str) -> bool:
    try:
        char.encode(codec)
    except UnicodeEncodeError:
        return False
    return True


def simplified_only() -> frozenset[int]:
    """CJK ideographs in GB2312 (Simplified Chinese) that JIS X 0208 (Japanese) lacks."""
    return frozenset(c for c in range(0x4E00, 0xA000) if _encodes(chr(c), "gb2312") and not _encodes(chr(c), "shift_jis"))


def gb2312_unified() -> frozenset[int]:
    """All GB2312 CJK ideographs plus CJK full-width punctuation for unified Simplified Chinese builds."""
    ideographs = (c for c in range(0x4E00, 0xA000) if _encodes(chr(c), "gb2312"))
    return frozenset(ideographs) | CJK_FULLWIDTH_PUNCTUATION


def _subset(source: Path, weight: int, codepoints: frozenset[int], out: Path):
    from fontTools import subset
    from fontTools.ttLib import TTFont
    from fontTools.varLib import instancer

    font = TTFont(source)
    axes = {"wght": float(weight)}
    if any(a.axisTag == "wdth" for a in font["fvar"].axes):
        axes["wdth"] = 100.0
    font = instancer.instantiateVariableFont(font, axes)
    for tag in DROP:
        if tag in font:
            del font[tag]
    options = subset.Options()
    options.layout_features = []
    options.notdef_outline = True
    options.hinting = False
    options.glyph_names = False
    subsetter = subset.Subsetter(options)
    subsetter.populate(unicodes=codepoints)
    subsetter.subset(font)
    font.save(out)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--commit", help="google/fonts commit (default: the one in fonts/noto/sources.json)")
    parser.add_argument(
        "--cjk-unified",
        action="store_true",
        help="generate unified Simplified Chinese subsets (full GB2312 + CJK punctuation, "
        "including Noto Serif SC) into an isolated directory without modifying fonts/noto/",
    )
    parser.add_argument(
        "--out-dir", type=Path, help="output directory (default: fonts/noto-cjk-unified/ for --cjk-unified, else fonts/noto/)"
    )
    args = parser.parse_args(argv)
    commit = args.commit
    if not commit:
        commit = json.loads((OUT / "sources.json").read_text())["commit"]
    out_dir = args.out_dir if args.out_dir is not None else (CJK_UNIFIED_OUT if args.cjk_unified else OUT)
    out_dir.mkdir(parents=True, exist_ok=True)
    if args.cjk_unified:
        upstream_files = CJK_UNIFIED_UPSTREAM
        outputs = CJK_UNIFIED_OUTPUTS
        sources = {"commit": commit, "mode": "cjk-unified", "files": {}}
        sets = {"cjk_unified": gb2312_unified()}
    else:
        upstream_files = UPSTREAM
        outputs = OUTPUTS
        sources = {"commit": commit, "ranges": [list(r) for r in REPLACE_RANGES], "files": {}}
        sets = {"replaced": replaced_codepoints(), "simplified": simplified_only()}
    with tempfile.TemporaryDirectory() as temp:
        downloads = {}
        for name, path in upstream_files.items():
            url = f"https://raw.githubusercontent.com/google/fonts/{commit}/{path}"
            target = Path(temp) / name
            print("Downloading", url, file=sys.stderr)
            with urllib.request.urlopen(url) as response:
                target.write_bytes(response.read())
            sources["files"][name] = {"source": url, "sha256": hashlib.sha256(target.read_bytes()).hexdigest()}
            downloads[name] = target
        (out_dir / "OFL.txt").write_bytes(downloads["OFL.txt"].read_bytes())
        for name, (upstream, weight, which) in outputs.items():
            _subset(downloads[upstream], weight, sets[which], out_dir / name)
            print(name, (out_dir / name).stat().st_size, file=sys.stderr)
    (out_dir / "sources.json").write_text(json.dumps(sources, indent=1) + "\n")


if __name__ == "__main__":
    main()
