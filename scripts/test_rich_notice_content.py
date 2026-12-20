"""Check restored presentation against native assets and target-run evidence."""

import hashlib
import io
import json
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image
from rich_notice_content import soup

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "inputs/bunker-notices-template-based.zip"


@pytest.fixture(scope="class")
def archive():
    z = zipfile.ZipFile(PACK)
    try:
        pack = json.loads(z.read("notices.json"))
        notices = {n["id"]: n for n in pack["notices"]}
        proof = json.loads(z.read("templates/rich-assets.json"))
        mapping = json.loads(z.read("templates/base-map.json"))["matches"]
        yield SimpleNamespace(z=z, pack=pack, notices=notices, proof=proof, mapping=mapping)
    finally:
        z.close()


@pytest.mark.skipif(not PACK.exists(), reason="Requires the built local notice candidate.")
class TestRichContent:
    def test_prisoner_restores_own_promotion_and_mechanics(self, archive):
        doc = soup(archive.notices[1500000039]["body"])
        text = doc.get_text(" ", strip=True)
        proof = next(m["rich_content"] for m in archive.mapping if m["gacha_id"] == 39)
        assert proof["title_graphic"]
        assert len(proof["promotion_panels"]) == 1
        assert len(doc.select("img")) >= 12
        for phrase in [
            "063y (Fractured Prisoner)",
            "Faulty Greatsword",
            "3,000 paid gems",
            "5 times",
            "200 shards",
            "At least one ★★★ or higher weapon",
            "Whenever a ★★★★ character weapon appears",
            "Each summon gives one shard",
        ]:
            assert phrase in text
        for wrong in ["Marie", "Passionflower", "Black Pearl", "1.5", "Aurora", "Season 005"]:
            assert wrong not in text
        assert len(doc.select("body")) == 1
        assert doc.select(".holding-period")

    def test_prisoner_art_is_pixel_identical_to_native_files(self, archive):
        proof = next(m["rich_content"] for m in archive.mapping if m["gacha_id"] == 39)
        pairs = [
            (proof["title_graphic"], "title_logo-Sprite.png"),
            (proof["promotion_panels"][0], "limited_39-Sprite-4541812388906258265.png"),
        ]
        for member, filename in pairs:
            actual = Image.open(io.BytesIO(archive.z.read(member))).convert("RGBA")
            expected = Image.open(ROOT / ".build/notice-audit/rich-notices" / filename).convert("RGBA")
            assert actual.size == expected.size
            assert actual.tobytes() == expected.tobytes()

    def test_all_new_images_have_integrity_and_no_missing_body_references(self, archive):
        names = set(archive.z.namelist())
        for p in archive.proof:
            raw = archive.z.read(p["member"])
            im = Image.open(io.BytesIO(raw)).convert("RGBA")
            assert hashlib.sha256(raw).hexdigest() == Path(p["member"]).stem
            assert hashlib.sha256(im.tobytes()).hexdigest() == p["rgba_sha256"]
            assert p["lossless_roundtrip_verified"]
        for m in archive.mapping:
            if m["action"] != "adapt_template":
                continue
            doc = soup(archive.notices[m["target_notice_id"]]["body"])
            for img in doc.select("img"):
                assert img["src"] in names, (m["gacha_id"], img["src"])

    def test_old_roster_price_and_player_cleanup_survive(self, archive):
        assert "Bloody Captain" not in archive.notices[1500010030]["body"]
        assert "200 shards" in archive.notices[1500000008]["body"]
        for n in archive.notices.values():
            if n["id"] < 1500000000:
                continue
            for removed in [
                "Details not established",
                "Page sources and limitations",
                "This table does not establish",
                "This is not a verified summon end time",
                "Exchange options recorded in original-run snapshot",
                "These dates come from native home-banner records",
            ]:
                assert removed not in n["body"]

    def test_original_notices_and_asset_bytes_stay_unchanged(self, archive):
        with zipfile.ZipFile(ROOT / "inputs/bunker-notices-complete-generated.zip") as original:
            pack = json.loads(original.read("notices.json"))
            unchanged = [n for n in pack["notices"] if n["id"] < 1500000000]
            assert len(unchanged) == 951
            for n in unchanged:
                assert archive.notices[n["id"]] == n
            for name in original.namelist():
                if name != "notices.json":
                    assert archive.z.read(name) == original.read(name)
