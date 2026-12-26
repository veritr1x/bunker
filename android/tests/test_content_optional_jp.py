"""Eligibility and explicit consent for the optional JP archive on either master."""

import json
import re
from pathlib import Path

from test_content_choices import CONFIG, TestTables, content


class TestOptionalJP(TestTables):
    def test_optional_archive_requires_matched_master_and_explicit_ids(self, monkeypatch):
        source = Path(content.__file__).with_name("japanese_campaigns.json")
        offers = [r for r in json.loads(source.read_text("utf-8")) if r.get("archive_home")]
        ids = [r["id"] for r in offers]
        assert sorted(ids) == sorted([54, 69, 81, 101, 102, 103, 104, 105, 131, 508001, 518001, 520001, 521001])
        for offer in offers:
            assert not re.search(r"estimat|based on global|pickup confirmed", offer["note"].lower())
            assert (source.parent / "campaign_art" / (offer["asset"] + ".png")).is_file()
        extras = [{"id": r["id"], "asset": r["asset"], "archive": True} for r in offers]
        listed = {"summons": extras, "homes": [], "japanese": extras}

        def banner(home, dest, art):
            return {
                "MomBannerId": home,
                "DestinationDomainType": 1,
                "DestinationDomainId": dest,
                "BannerAssetName": art,
                "StartDatetime": 1620000000000,
            }

        for marker in [32, 27]:
            rows = [banner(marker, 34, "limited_34")]
            rows.extend(banner(r["archive_home"], r["id"], r["asset"]) for r in offers)
            path = self.dir / "EntityMMomBannerTable.json"
            path.write_text(json.dumps(rows))
            with monkeypatch.context() as patch_list:
                patch_list.setattr(content, "_server_list", lambda: listed)
                optional = {content.SUMMON_KEY + dest: dest for dest in ids}
                assert content.japanese_campaigns() == optional
                everything = content.normal(content.everything(), CONFIG)
                assert "japanese" not in content.server_choice(everything, CONFIG)["summons"]
                for key, dest in optional.items():
                    choice = content.normal({"summons": {"mode": "choose", "ids": [key]}}, CONFIG)
                    selected = content.server_choice(choice, CONFIG)["summons"]
                    assert selected["japanese"] == [dest]
                    assert set(selected["open"]).intersection(ids) == {dest}
                rows[1]["BannerAssetName"] = "limited_other"
                path.write_text(json.dumps(rows))
                assert content.SUMMON_KEY + 69 not in content.japanese_campaigns()
                path.write_text(json.dumps(rows[1:]))
                assert content.japanese_campaigns() == {}
