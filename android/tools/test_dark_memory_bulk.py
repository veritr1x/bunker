"""Grant all missing and Upgrade all weapons leave Dark Memory weapons out
unless their box is ticked (patches/lunar-base-zzzzzzzzzzzz-dark-memory-bulk.patch).

Run after scripts/prepare.py, with fastapi installed:
    python3 -m unittest android/tools/test_dark_memory_bulk.py
"""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app/src/main/python"))
try:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from web.services import upgrade_service, weapon_service
    from web.routes import upgrade_manager, weapon_editor
except ImportError as e:  # not prepared, or no fastapi in this Python
    raise unittest.SkipTest(f"Pod Programs modules unavailable: {e}")

DARK_FINAL = 410031


def record(wid, group):
    return weapon_service.WeaponRecord(id=wid, name=str(wid), rarity=50, group_key=group, chain_size=2)


CATALOG = [record(DARK_FINAL, weapon_service.GROUP_DARK_MEMORY), record(420031, weapon_service.GROUP_DARK_MEMORY),
           record(300001, weapon_service.GROUP_OTHER_R40), record(200001, weapon_service.GROUP_R30)]


class GrantAllMissing(unittest.TestCase):
    def grant(self, **kwargs):
        with mock.patch.object(weapon_service, "get_catalog", return_value=CATALOG), \
             mock.patch.object(weapon_service, "grant_weapons", side_effect=lambda u, ids, o, c: ids) as grant:
            weapon_service.grant_all_missing(1, {200001}, 10, **kwargs)
            return grant.call_args.args[1]

    def test_dark_memory_left_out_by_default(self):
        self.assertEqual(self.grant(), [300001])

    def test_dark_memory_included_when_asked(self):
        self.assertEqual(self.grant(include_dark_memory=True), [DARK_FINAL, 420031, 300001])


class WeaponCapacity(unittest.TestCase):
    def test_stock_and_custom_limits(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(weapon_service.config, "MASTERDATA_DIR", Path(tmp)):
            path = Path(tmp) / "EntityMConfigTable.json"
            for configured, limit in [(999, 2000), (2000, 2000), (500, 500), (2750, 2750)]:
                with self.subTest(configured=configured):
                    path.write_text(json.dumps([
                        {"ConfigKey": "POSSESSION_COUNT_LIMIT_PARTS", "Value": "999"},
                        {"ConfigKey": "POSSESSION_COUNT_LIMIT_WEAPON", "Value": str(configured)},
                    ]))
                    self.assertEqual(weapon_service.inventory_cap(), limit)
                    weapon_service._check_inventory_capacity(limit - 2, 2)
                    with self.assertRaisesRegex(weapon_service.WeaponError, "1 more slot "):
                        weapon_service._check_inventory_capacity(limit - 2, 3)

    def test_missing_limit_refuses_grants(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(weapon_service.config, "MASTERDATA_DIR", Path(tmp)):
            with self.assertRaises(weapon_service.WeaponError):
                weapon_service._check_inventory_capacity(0, 1)


class DarkMemoryIds(unittest.TestCase):
    def test_whole_chain_of_an_eleven_step_dark_memory(self):
        rows = [{"WeaponEvolutionGroupId": 1, "EvolutionOrder": n, "WeaponId": DARK_FINAL - 10 + n} for n in range(11)]
        # The final form: the documented R50 id.
        rows[-1]["WeaponId"] = DARK_FINAL
        # A two-step chain and an eleven-step chain that does not end in a Dark Memory id.
        rows += [{"WeaponEvolutionGroupId": 2, "EvolutionOrder": n, "WeaponId": 300001 + n} for n in range(2)]
        rows += [{"WeaponEvolutionGroupId": 3, "EvolutionOrder": n, "WeaponId": 700000 + n} for n in range(11)]
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "EntityMWeaponEvolutionGroupTable.json").write_text(json.dumps(rows))
            with mock.patch.object(weapon_service.config, "MASTERDATA_DIR", Path(tmp)), \
                 mock.patch.object(weapon_service, "_dark_memory_ids", None):
                ids = weapon_service.dark_memory_weapon_ids()
        self.assertEqual(len(ids), 11)
        self.assertIn(DARK_FINAL, ids)
        self.assertIn(rows[0]["WeaponId"], ids)
        self.assertNotIn(300001, ids)
        self.assertNotIn(700010, ids)


class UpgradeAllWeapons(unittest.TestCase):
    def request(self, **kwargs):
        sent = {}
        with mock.patch.object(weapon_service, "dark_memory_weapon_ids", return_value=frozenset({7, 5})), \
             mock.patch.object(upgrade_service, "_ensure_shim_available"), \
             mock.patch.object(upgrade_service, "_ensure_master_data", return_value="master.bin"), \
             mock.patch.object(upgrade_service.backup_service, "create_backup"), \
             mock.patch.object(upgrade_service, "_invoke_shim", side_effect=lambda req, timeout: sent.update(req) or {"applied": 3}):
            upgrade_service.upgrade_all_weapons(1, **kwargs)
        return sent

    def test_shim_skips_dark_memory_by_default(self):
        self.assertEqual(self.request()["skip_weapon_ids"], [5, 7])

    def test_shim_upgrades_everything_when_asked(self):
        self.assertEqual(self.request(include_dark_memory=True)["skip_weapon_ids"], [])


class Routes(unittest.TestCase):
    def client(self, router):
        app = FastAPI()
        app.include_router(router)
        return TestClient(app)

    def test_grant_route_reads_the_box(self):
        outcome = weapon_service.BatchOutcome(succeeded=0, duration_ms=0, granted_ids=[])
        with mock.patch.object(weapon_editor.userdata_service, "get_owned_weapon_ids", return_value=set()), \
             mock.patch.object(weapon_editor.userdata_service, "get_weapon_inventory_count", return_value=0), \
             mock.patch.object(weapon_service, "grant_all_missing", return_value=outcome) as grant:
            client = self.client(weapon_editor.router)
            client.post("/users/1/edit/weapons/grant_all_missing")
            client.post("/users/1/edit/weapons/grant_all_missing?include_dark_memory=true")
        self.assertEqual([c.args[3] for c in grant.call_args_list], [False, True])

    def test_upgrade_route_reads_the_box(self):
        outcome = upgrade_service.UpgradeOutcome(succeeded=0, duration_ms=0, detail={})
        with mock.patch.object(upgrade_service, "upgrade_all_weapons", return_value=outcome) as upgrade:
            client = self.client(upgrade_manager.router)
            client.post("/users/1/upgrades/upgrade_all_weapons")
            client.post("/users/1/upgrades/upgrade_all_weapons?include_dark_memory=true")
        self.assertEqual([c.args[1] for c in upgrade.call_args_list], [False, True])


if __name__ == "__main__":
    unittest.main()
