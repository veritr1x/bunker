"""Check restored native thumbnails against original notice examples and data."""

import io
import json
import zipfile
from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from PIL import Image, ImageChops, ImageStat
from rich_notice_content import RichNotices

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "inputs/bunker-notices-template-based.zip"


@pytest.fixture(scope="class")
def notice_library():
    return RichNotices([], {})


def image(lib, family, ident):
    member = lib.notice_icons.icon(family, ident)
    return Image.open(io.BytesIO(lib.images[member])).convert("RGBA")


@pytest.mark.skipif(
    not (
        PACK.is_file()
        and (ROOT / "inputs/historical-apks/artwork/1.5.7/manifest.json").is_file()
        and (ROOT / "inputs/master/EntityMCostumeTable.json").is_file()
    ),
    reason="Requires local native assets and the built notice pack.",
)
class TestNoticeIcons:
    @pytest.mark.parametrize(
        ("family", "ident", "filename"),
        [
            ("costumes", 32004, "b8e3672c47594a7987a427d880198e391f7d04521c32bc41d59a1c5de57cd6b1"),
            ("weapons", 320051, "59223a04f8ef1e08908a82ed72dd5dc94b183ec2d3b21869d54d47ab108687c9"),
        ],
        ids=["costumes", "weapons"],
    )
    def test_original_notice_geometry_and_colors(self, notice_library, family, ident, filename):
        actual = image(notice_library, family, ident)
        original = Image.open(ROOT / "artifacts/notice-template-review/img" / f"{filename}.webp").convert("RGBA")
        assert actual.size == original.size
        # Published web images have different compression from native
        # textures, but matching placement gives a close pixel match.
        assert max(ImageStat.Stat(ImageChops.difference(actual, original)).mean[:3]) < 16
        assert actual.getextrema()[3] == (255, 255)

    def test_same_weapon_art_keeps_distinct_evolution_rarity(self, notice_library):
        first = notice_library.notice_icons.icon("weapons", 220051)
        second = notice_library.notice_icons.icon("weapons", 220052)
        assert first != second
        proof = {p["native_id"]: p for p in notice_library.evidence if p.get("composite_key")}
        assert proof[220051]["asset"] == proof[220052]["asset"]
        assert "thumbnail_frame_gold" in [r["name"] for r in proof[220051]["native_layers"]]
        assert "thumbnail_frame_rainbow" in [r["name"] for r in proof[220052]["native_layers"]]

    def test_costume_and_weapon_badges_use_native_identity(self, notice_library):
        image(notice_library, "costumes", 32004)
        image(notice_library, "weapons", 320051)
        proof = {p["native_id"]: p for p in notice_library.evidence if p.get("composite_key")}
        assert proof[32004]["weapon_type_offset"] == [0, 0]
        assert proof[320051]["weapon_type_offset"] == [0, 34]
        assert "attribute_water" in [r["name"] for r in proof[320051]["native_layers"]]
        assert "weapon_icon_spear" in [r["name"] for r in proof[32004]["native_layers"]]

    def test_built_pack_has_framed_costumes_and_weapons_only(self, notice_library):
        with zipfile.ZipFile(PACK) as z:
            proof = json.loads(z.read("templates/rich-assets.json"))
            members = {p["member"] for p in proof if p.get("composite_key")}
            bare = {
                p["member"]
                for p in proof
                if p.get("source_png") and any(s in p["source_png"] for s in ["/costumes/", "/weapons/", "\\costumes\\", "\\weapons\\"])
            }
            count = 0
            for n in json.loads(z.read("notices.json"))["notices"]:
                if n["id"] < 1500000000:
                    continue
                for img in BeautifulSoup(n["body"], "html.parser").select("img"):
                    assert img.get("src") not in bare, (n["id"], img)
                    if img.get("src") in members:
                        count += 1
            assert count > 1000
            for member in members:
                assert Image.open(io.BytesIO(z.read(member))).size == (110, 110)
