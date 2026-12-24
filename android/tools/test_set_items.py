"""Pod Programs › Item Editor › Set (android_items.py): an amount becomes the item's count.

The save is backed up before the editing shim's
"set_possession_batch" (bunker_set_items.go); amounts out of range are refused
before either. Every amount row has Set beside Grant. The shim and backups are
stubbed. Needs the uv environment.
"""

import re
import tempfile
from pathlib import Path
from types import SimpleNamespace

import android_items
import bunker_ui
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from lunar_base.web import config
from lunar_base.web.services import backup_service, memoir_service, weapon_service

ROOT = Path(__file__).resolve().parents[2]


class TestSetItems:
    @pytest.fixture(autouse=True)
    def item_editor(self, monkeypatch):
        self.items = android_items
        self._tmp = tempfile.TemporaryDirectory()
        try:
            self.dir = Path(self._tmp.name)
            self.calls = []

            def shim(payload):
                self.calls.append(("shim", payload))
                return {"ok": True, "applied": len(payload["grants"])}

            def create_backup(reason="manual"):
                self.calls.append(("backup", reason))
                return SimpleNamespace(filename="backup.db")

            monkeypatch.setattr(config, "GAME_DB_PATH", self.dir / "game.db")
            monkeypatch.setattr(android_items, "_shim", shim)
            monkeypatch.setattr(backup_service, "create_backup", create_backup)
            yield
        finally:
            self._tmp.cleanup()

    @pytest.fixture
    def client(self, item_editor):
        app = FastAPI()
        app.include_router(self.items.router)
        return TestClient(app)

    def test_set_backs_up_then_writes_the_amount(self, client):
        r = client.post("/users/1/edit/items/set", json={"possession_type": 6, "possession_id": 108, "count": 0})
        assert r.json() == {"ok": True, "results": [{"possession_type": 6, "possession_id": 108, "amount": 0}]}
        assert self.calls == [
            ("backup", "item-editor"),
            (
                "shim",
                {
                    "action": "set_possession_batch",
                    "db_path": str(config.GAME_DB_PATH),
                    "user_id": 1,
                    "grants": [{"possession_type": 6, "possession_id": 108, "count": 0}],
                },
            ),
        ]

    def test_out_of_range_refused_without_backup(self, client):
        for body in (
            {"possession_type": 6, "possession_id": 1, "count": -1},
            {"possession_type": 6, "possession_id": 1, "count": 2_147_483_648},
            {"possession_type": 6, "possession_id": 1, "count": "12"},
            {"possession_type": 1, "possession_id": 1, "count": 5},
        ):
            r = client.post("/users/1/edit/items/set", json=body)
            assert r.status_code == 400, body
            assert not r.json()["ok"]
        assert self.calls == []


class TestGearEditors:
    def test_starter_grants_use_the_base_once_and_skip_owned(self, monkeypatch):
        weapons = weapon_service
        chain = [{"WeaponId": 10}, {"WeaponId": 11}]
        assert weapons._classify_chain(chain, {"RarityType": 20}) == ("r20", 10)
        starters = [weapons.WeaponRecord(i, "Starter", 20, "r20", 2) for i in (10, 20)]
        backup_calls, grant_calls = [], []

        def create_backup(reason="manual"):
            backup_calls.append(reason)

        def invoke_shim(payload):
            grant_calls.append(payload)

        monkeypatch.setattr(weapons, "get_catalog", lambda: starters)
        monkeypatch.setattr(weapons, "inventory_cap", lambda: 2)
        monkeypatch.setattr(weapons, "_ensure_shim_available", lambda: None)
        monkeypatch.setattr(weapons, "_ensure_master_data", lambda: "master")
        monkeypatch.setattr(weapons.backup_service, "create_backup", create_backup)
        monkeypatch.setattr(weapons, "_invoke_shim", invoke_shim)
        (group,) = weapons.grouped_catalog({20})
        assert (group["key"], group["owned_count"], group["total_count"]) == ("r20", 1, 2)
        with pytest.raises(weapons.WeaponError):
            weapons.grant_all_missing(1, set(), 1)
        assert backup_calls == []
        result = weapons.grant_weapons(1, [10, 10, 11, 20], {20}, 1)
        assert result.granted_ids == [10]
        assert grant_calls[0]["weapons"] == [{"weapon_id": 10, "extra_story_unlocks": []}]
        assert backup_calls == ["weapon-editor"]

    def test_variations_resolve_display_and_owned_variants_without_assuming_part_ids(self, monkeypatch):
        # lunar_base.web.routes builds Jinja2Templates at import; keep after app tests install text into templates.
        from lunar_base.web.routes import memoir_editor  # noqa: PLC0415 - import after app tests install template text

        memoirs = memoir_service
        groups = (401, 407, 413)
        tables = {
            "Parts": [
                {"PartsId": i + base, "PartsGroupId": g, "RarityType": rarity, "PartsInitialLotteryId": 1}
                for i, g in enumerate(groups)
                for base, rarity in ((10, 10), (80, 40))
            ],
            "PartsGroup": [{"PartsGroupId": g, "PartsSeriesId": i + 1} for i, g in enumerate(groups)],
            "EventQuestDisplayItemGroup": [
                {"EventQuestDisplayItemGroupId": 5, "PossessionType": 4, "PossessionId": i, "SortOrder": i} for i in (12, 11, 10, 10)
            ],
            "EventQuestChapter": [{"EventQuestChapterId": i, "EventQuestType": 2, "EventQuestDisplayItemGroupId": 5} for i in (317, 333)],
        }
        names = {
            "event": {317: {"name": "Variation: A. Phantom"}},
            "memoir": {p["PartsId"]: {"name": "Experience"} for p in tables["Parts"]},
        }
        backup_calls, grant_calls = [], []

        def create_backup(reason="manual"):
            backup_calls.append(reason)

        def invoke_shim(payload):
            grant_calls.append(payload)
            return {"applied": 3}

        monkeypatch.setattr(bunker_ui, "_table", tables.get)
        monkeypatch.setattr(bunker_ui, "names", names.get)
        monkeypatch.setattr(memoirs, "_ensure_shim_available", lambda: None)
        monkeypatch.setattr(memoirs.backup_service, "create_backup", create_backup)
        monkeypatch.setattr(memoirs, "_invoke_shim", invoke_shim)
        events = [s for s in memoirs.list_sets() if s.get("event")]
        assert {s["id"] for s in events} == {317, 333}
        assert memoirs.get_set(317)["name"] == "Variation: Aurora Phantom"
        assert not any(s["series_id"] or s["bonus_2"] or s["bonus_3"] for s in events)
        specs = [{"group_id": g, "primary_key": "atk_pct", "subs": []} for g in groups]
        with pytest.raises(memoirs.MemoirError):
            memoirs.grant_set(1, 317, specs, 997)
        with pytest.raises(memoirs.MemoirError):
            memoirs.grant_set(1, 317, list(reversed(specs)), 0)
        assert backup_calls == []
        memoirs.grant_set(1, 317, specs, 996, legal=True)
        rows = grant_calls[0]["memoirs"]
        assert [(m["parts_group_id"], m["parts_id"]) for m in rows] == list(zip(groups, (80, 81, 82), strict=False))
        assert backup_calls == ["memoir-editor"]
        item = SimpleNamespace(parts_id=10, level=1, user_parts_uuid="example")
        monkeypatch.setattr(memoir_editor.userdata_service, "list_owned_memoirs", lambda *args, **kwargs: [item])
        assert "Experience" in memoir_editor._inventory(1)["options"][0]["label"]


class TestPage:
    def test_every_amount_row_has_set_beside_grant(self):
        text = (ROOT / "overlays/python/web/templates/user_items.html").read_text()
        amount_rows = re.findall(
            r'<input type="number"[^>]*data-amount>\s*<button type="submit">.*?</button>\s*(<button[^>]*>)?', text, re.DOTALL
        )
        assert len(amount_rows) == 3  # each tab's rows, paid gems, free gems
        for after in amount_rows:
            assert "data-set" in after
