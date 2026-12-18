#!/usr/bin/env python3
"""Pod Programs › Item Editor › Set (android_items.py): an amount becomes the
item's count. The save is backed up before the editing shim's
"set_possession_batch" (bunker_set_items.go); amounts out of range are refused
before either. Every amount row has Set beside Grant. The shim and backups are
stubbed. Needs the Android Python requirements."""
from pathlib import Path
import re, sys, tempfile, unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "android/app/src/main/python"))
from web import config  # noqa: E402


class SetItems(unittest.TestCase):
    def setUp(self):
        import android_items as items
        from web.services import backup_service
        self.items = items
        self.dir = Path(tempfile.mkdtemp())
        self.calls = []

        def shim(payload):
            self.calls.append(("shim", payload))
            return {"ok": True, "applied": len(payload["grants"])}

        def create_backup(reason="manual"):
            self.calls.append(("backup", reason))
            return mock.Mock(filename="backup.db")

        self.patches = [mock.patch.object(config, "GAME_DB_PATH", self.dir / "game.db"),
                        mock.patch.object(items, "_shim", shim),
                        mock.patch.object(backup_service, "create_backup", create_backup)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def client(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        app = FastAPI()
        app.include_router(self.items.router)
        return TestClient(app)

    def test_set_backs_up_then_writes_the_amount(self):
        r = self.client().post("/users/1/edit/items/set", json={"possession_type": 6, "possession_id": 108, "count": 0})
        self.assertEqual(r.json(), {"ok": True, "results": [{"possession_type": 6, "possession_id": 108, "amount": 0}]})
        self.assertEqual(self.calls, [
            ("backup", "item-editor"),
            ("shim", {"action": "set_possession_batch", "db_path": str(config.GAME_DB_PATH), "user_id": 1,
                      "grants": [{"possession_type": 6, "possession_id": 108, "count": 0}]})])

    def test_out_of_range_refused_without_backup(self):
        c = self.client()
        for body in ({"possession_type": 6, "possession_id": 1, "count": -1},
                     {"possession_type": 6, "possession_id": 1, "count": 2_147_483_648},
                     {"possession_type": 6, "possession_id": 1, "count": "12"},
                     {"possession_type": 1, "possession_id": 1, "count": 5}):
            r = c.post("/users/1/edit/items/set", json=body)
            self.assertEqual(r.status_code, 400, body)
            self.assertFalse(r.json()["ok"])
        self.assertEqual(self.calls, [])


class GearEditors(unittest.TestCase):
    def test_starter_grants_use_the_base_once_and_skip_owned(self):
        from web.services import weapon_service as weapons
        chain = [{"WeaponId": 10}, {"WeaponId": 11}]
        self.assertEqual(weapons._classify_chain(chain, {"RarityType": 20}), ("r20", 10))
        starters = [weapons.WeaponRecord(i, "Starter", 20, "r20", 2) for i in (10, 20)]
        with mock.patch.object(weapons, "get_catalog", return_value=starters), \
                mock.patch.object(weapons, "inventory_cap", return_value=2), \
                mock.patch.object(weapons, "_ensure_shim_available"), \
                mock.patch.object(weapons, "_ensure_master_data", return_value="master"), \
                mock.patch.object(weapons.backup_service, "create_backup") as backup, \
                mock.patch.object(weapons, "_invoke_shim") as grant:
            group, = weapons.grouped_catalog({20})
            self.assertEqual((group["key"], group["owned_count"], group["total_count"]), ("r20", 1, 2))
            with self.assertRaises(weapons.WeaponError):
                weapons.grant_all_missing(1, set(), 1)
            backup.assert_not_called()
            result = weapons.grant_weapons(1, [10, 10, 11, 20], {20}, 1)
            self.assertEqual(result.granted_ids, [10])
            self.assertEqual(grant.call_args.args[0]["weapons"], [{"weapon_id": 10, "extra_story_unlocks": []}])
            backup.assert_called_once_with(reason="weapon-editor")

    def test_variations_resolve_display_and_owned_variants_without_assuming_part_ids(self):
        from web.services import memoir_service as memoirs
        from web.routes import memoir_editor
        from types import SimpleNamespace
        groups = (401, 407, 413)
        tables = {
            "Parts": [dict(PartsId=i + base, PartsGroupId=g, RarityType=rarity, PartsInitialLotteryId=1)
                      for i, g in enumerate(groups) for base, rarity in ((10, 10), (80, 40))],
            "PartsGroup": [dict(PartsGroupId=g, PartsSeriesId=i + 1) for i, g in enumerate(groups)],
            "EventQuestDisplayItemGroup": [dict(EventQuestDisplayItemGroupId=5, PossessionType=4,
                                                PossessionId=i, SortOrder=i) for i in (12, 11, 10, 10)],
            "EventQuestChapter": [dict(EventQuestChapterId=i, EventQuestType=2, EventQuestDisplayItemGroupId=5)
                                  for i in (317, 333)],
        }
        names = {"event": {317: {"name": "Variation: A. Phantom"}},
                 "memoir": {p["PartsId"]: {"name": "Experience"} for p in tables["Parts"]}}
        with mock.patch("bunker_ui._table", side_effect=tables.get), \
                mock.patch("bunker_ui.names", side_effect=names.get), \
                mock.patch.object(memoirs, "_ensure_shim_available"), \
                mock.patch.object(memoirs.backup_service, "create_backup") as backup, \
                mock.patch.object(memoirs, "_invoke_shim", return_value={"applied": 3}) as grant:
            events = [s for s in memoirs.list_sets() if s.get("event")]
            self.assertEqual({s["id"] for s in events}, {317, 333})
            self.assertEqual(memoirs.get_set(317)["name"], "Variation: Aurora Phantom")
            self.assertFalse(any(s["series_id"] or s["bonus_2"] or s["bonus_3"] for s in events))
            specs = [dict(group_id=g, primary_key="atk_pct", subs=[]) for g in groups]
            with self.assertRaises(memoirs.MemoirError):
                memoirs.grant_set(1, 317, specs, 997)
            with self.assertRaises(memoirs.MemoirError):
                memoirs.grant_set(1, 317, list(reversed(specs)), 0)
            backup.assert_not_called()
            memoirs.grant_set(1, 317, specs, 996, legal=True)
            rows = grant.call_args.args[0]["memoirs"]
            self.assertEqual([(m["parts_group_id"], m["parts_id"]) for m in rows], list(zip(groups, (80, 81, 82))))
            backup.assert_called_once_with(reason="memoir-editor")
            item = SimpleNamespace(parts_id=10, level=1, user_parts_uuid="example")
            with mock.patch.object(memoir_editor.userdata_service, "list_owned_memoirs", return_value=[item]):
                self.assertIn("Experience", memoir_editor._inventory(1)["options"][0]["label"])


class Page(unittest.TestCase):
    def test_every_amount_row_has_set_beside_grant(self):
        text = (ROOT / "overlays/python/web/templates/user_items.html").read_text()
        amount_rows = re.findall(r'<input type="number"[^>]*data-amount>\s*<button type="submit">.*?</button>\s*(<button[^>]*>)?', text, re.S)
        self.assertEqual(len(amount_rows), 3)  # each tab's rows, paid gems, free gems
        for after in amount_rows:
            self.assertIn("data-set", after)


if __name__ == "__main__":
    unittest.main()
