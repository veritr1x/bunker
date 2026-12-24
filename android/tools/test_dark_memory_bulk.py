"""Grant all missing and Upgrade all weapons leave Dark Memory weapons out unless their box is ticked.

See patches/lunar-base-zzzzzzzzzzzz-dark-memory-bulk.patch.

Run after scripts/prepare.py:
    uv run python -m pytest android/tools/test_dark_memory_bulk.py
"""

import json
import tempfile
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from lunar_base.web.routes import upgrade_manager, weapon_editor
from lunar_base.web.services import upgrade_service, weapon_service

DARK_FINAL = 410031


def record(wid, group):
    return weapon_service.WeaponRecord(id=wid, name=str(wid), rarity=50, group_key=group, chain_size=2)


CATALOG = [
    record(DARK_FINAL, weapon_service.GROUP_DARK_MEMORY),
    record(420031, weapon_service.GROUP_DARK_MEMORY),
    record(300001, weapon_service.GROUP_OTHER_R40),
    record(200001, weapon_service.GROUP_R30),
]


@pytest.fixture
def make_client():
    def client(router):
        app = FastAPI()
        app.include_router(router)
        return TestClient(app)

    return client


class TestGrantAllMissing:
    def grant(self, monkeypatch, **kwargs):
        granted = []

        def fake_grant_weapons(user_id, weapon_ids, owned_ids, inventory_count):
            granted.append(weapon_ids)
            return weapon_ids

        monkeypatch.setattr(weapon_service, "get_catalog", lambda: CATALOG)
        monkeypatch.setattr(weapon_service, "grant_weapons", fake_grant_weapons)
        weapon_service.grant_all_missing(1, {200001}, 10, **kwargs)
        return granted[0]

    def test_dark_memory_left_out_by_default(self, monkeypatch):
        assert self.grant(monkeypatch) == [300001]

    def test_dark_memory_included_when_asked(self, monkeypatch):
        assert self.grant(monkeypatch, include_dark_memory=True) == [DARK_FINAL, 420031, 300001]


class TestWeaponCapacity:
    @pytest.mark.parametrize(
        ("configured", "limit"),
        [(999, 2000), (2000, 2000), (500, 500), (2750, 2750)],
        ids=["999_to_2000", "2000_to_2000", "500_to_500", "2750_to_2750"],
    )
    def test_stock_and_custom_limits(self, configured, limit, monkeypatch):
        with tempfile.TemporaryDirectory() as tmp:
            monkeypatch.setattr(weapon_service.config, "MASTERDATA_DIR", Path(tmp))
            path = Path(tmp) / "EntityMConfigTable.json"
            path.write_text(
                json.dumps(
                    [
                        {"ConfigKey": "POSSESSION_COUNT_LIMIT_PARTS", "Value": "999"},
                        {"ConfigKey": "POSSESSION_COUNT_LIMIT_WEAPON", "Value": str(configured)},
                    ]
                )
            )
            assert weapon_service.inventory_cap() == limit
            weapon_service._check_inventory_capacity(limit - 2, 2)
            with pytest.raises(weapon_service.WeaponError, match="1 more slot "):
                weapon_service._check_inventory_capacity(limit - 2, 3)

    def test_missing_limit_refuses_grants(self, monkeypatch):
        with tempfile.TemporaryDirectory() as tmp:
            monkeypatch.setattr(weapon_service.config, "MASTERDATA_DIR", Path(tmp))
            with pytest.raises(weapon_service.WeaponError):
                weapon_service._check_inventory_capacity(0, 1)


class TestDarkMemoryIds:
    def test_whole_chain_of_an_eleven_step_dark_memory(self, monkeypatch):
        rows = [{"WeaponEvolutionGroupId": 1, "EvolutionOrder": n, "WeaponId": DARK_FINAL - 10 + n} for n in range(11)]
        # The final form: the documented R50 id.
        rows[-1]["WeaponId"] = DARK_FINAL
        # A two-step chain and an eleven-step chain that does not end in a Dark Memory id.
        rows += [{"WeaponEvolutionGroupId": 2, "EvolutionOrder": n, "WeaponId": 300001 + n} for n in range(2)]
        rows += [{"WeaponEvolutionGroupId": 3, "EvolutionOrder": n, "WeaponId": 700000 + n} for n in range(11)]
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "EntityMWeaponEvolutionGroupTable.json").write_text(json.dumps(rows))
            monkeypatch.setattr(weapon_service.config, "MASTERDATA_DIR", Path(tmp))
            monkeypatch.setattr(weapon_service, "_dark_memory_ids", None)
            ids = weapon_service.dark_memory_weapon_ids()
        assert len(ids) == 11
        assert DARK_FINAL in ids
        assert rows[0]["WeaponId"] in ids
        assert 300001 not in ids
        assert 700010 not in ids


class TestUpgradeAllWeapons:
    def request(self, monkeypatch, **kwargs):
        sent = {}

        def fake_invoke_shim(request, timeout):
            sent.update(request)
            return {"applied": 3}

        monkeypatch.setattr(weapon_service, "dark_memory_weapon_ids", lambda: frozenset({7, 5}))
        monkeypatch.setattr(upgrade_service, "_ensure_shim_available", lambda *args, **kwargs: None)
        monkeypatch.setattr(upgrade_service, "_ensure_master_data", lambda *args, **kwargs: "master.bin")
        monkeypatch.setattr(upgrade_service.backup_service, "create_backup", lambda *args, **kwargs: None)
        monkeypatch.setattr(upgrade_service, "_invoke_shim", fake_invoke_shim)
        upgrade_service.upgrade_all_weapons(1, **kwargs)
        return sent

    def test_shim_skips_dark_memory_by_default(self, monkeypatch):
        assert self.request(monkeypatch)["skip_weapon_ids"] == [5, 7]

    def test_shim_upgrades_everything_when_asked(self, monkeypatch):
        assert self.request(monkeypatch, include_dark_memory=True)["skip_weapon_ids"] == []


class TestRoutes:
    def test_grant_route_reads_the_box(self, make_client, monkeypatch):
        outcome = weapon_service.BatchOutcome(succeeded=0, duration_ms=0, granted_ids=[])
        calls = []

        def fake_grant_all_missing(user_id, owned_ids, inventory_count, include_dark_memory=False):
            calls.append(include_dark_memory)
            return outcome

        monkeypatch.setattr(weapon_editor.userdata_service, "get_owned_weapon_ids", lambda user_id: set())
        monkeypatch.setattr(weapon_editor.userdata_service, "get_weapon_inventory_count", lambda user_id: 0)
        monkeypatch.setattr(weapon_service, "grant_all_missing", fake_grant_all_missing)
        client = make_client(weapon_editor.router)
        client.post("/users/1/edit/weapons/grant_all_missing")
        client.post("/users/1/edit/weapons/grant_all_missing?include_dark_memory=true")
        assert calls == [False, True]

    def test_upgrade_route_reads_the_box(self, make_client, monkeypatch):
        outcome = upgrade_service.UpgradeOutcome(succeeded=0, duration_ms=0, detail={})
        calls = []

        def fake_upgrade_all_weapons(user_id, include_dark_memory=False):
            calls.append(include_dark_memory)
            return outcome

        monkeypatch.setattr(upgrade_service, "upgrade_all_weapons", fake_upgrade_all_weapons)
        client = make_client(upgrade_manager.router)
        client.post("/users/1/upgrades/upgrade_all_weapons")
        client.post("/users/1/upgrades/upgrade_all_weapons?include_dark_memory=true")
        assert calls == [False, True]
