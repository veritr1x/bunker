"""Eligibility and explicit consent for the optional JP archive on either master."""
import json
from pathlib import Path
from unittest import mock

from test_content_choices import CONFIG, Tables, content


class OptionalJP(Tables):
    def test_optional_archive_requires_matched_master_and_explicit_ids(self):
        source = Path(content.__file__).with_name("japanese_campaigns.json")
        offers = [r for r in json.loads(source.read_text("utf-8")) if r.get("archive_home")]
        ids = [r["id"] for r in offers]
        self.assertCountEqual(ids, [54, 69, 81, 101, 102, 103, 104, 105, 131, 508001, 518001, 520001, 521001])
        for offer in offers:
            self.assertNotRegex(offer["note"].lower(), r"estimat|based on global|pickup confirmed")
            self.assertTrue((source.parent / "campaign_art" / (offer["asset"] + ".png")).is_file())
        extras = [{"id": r["id"], "asset": r["asset"], "archive": True} for r in offers]
        listed = {"summons": extras, "homes": [], "japanese": extras}

        def banner(home, dest, art):
            return dict(MomBannerId=home, DestinationDomainType=1, DestinationDomainId=dest,
                        BannerAssetName=art, StartDatetime=1620000000000)

        for marker in [32, 27]:
            rows = [banner(marker, 34, "limited_34")]
            rows.extend(banner(r["archive_home"], r["id"], r["asset"]) for r in offers)
            path = self.dir / "EntityMMomBannerTable.json"
            path.write_text(json.dumps(rows))
            with self.subTest(marker=marker), mock.patch.object(content, "_server_list", return_value=listed):
                optional = {content.SUMMON_KEY + dest: dest for dest in ids}
                self.assertEqual(content.japanese_campaigns(), optional)
                everything = content.normal(content.everything(), CONFIG)
                self.assertNotIn("japanese", content.server_choice(everything, CONFIG)["summons"])
                for key, dest in optional.items():
                    choice = content.normal({"summons": {"mode": "choose", "ids": [key]}}, CONFIG)
                    selected = content.server_choice(choice, CONFIG)["summons"]
                    self.assertEqual(selected["japanese"], [dest])
                    self.assertEqual(set(selected["open"]).intersection(ids), {dest})
                rows[1]["BannerAssetName"] = "limited_other"
                path.write_text(json.dumps(rows))
                self.assertNotIn(content.SUMMON_KEY + 69, content.japanese_campaigns())
                path.write_text(json.dumps(rows[1:]))
                self.assertEqual(content.japanese_campaigns(), {})
