"""Pod Programs › Gift (android_gift.py): the catalog by purpose, sending and the waiting gifts.

Needs the uv environment.
"""

import json
import re
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlparse

import android_gift as gift
import bunker_text
import jinja2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from lunar_base.web import config

ROOT = Path(__file__).resolve().parents[2]

DAY = 86_400_000
NOW = 1_700_000_000_000
DREAM_NAME = "Mama's Dream Summons Ticket"
DREAM_TICKETS = {6064: "2.5 Year Anniversary", 6069: "Year-End", 6072: "3rd Anniversary"}


def rec(i, name, **kw):
    return dict({"id": i, "name": name, "name_found": True}, **kw)


NAMES = {
    "consumables": [
        rec(1, "Gold", ConsumableItemType=100, ConsumableItemTermId=0),
        rec(1002, "Premium Summon Ticket", ConsumableItemType=200, ConsumableItemTermId=0),
        rec(3007, "Event Small Stamina Boost", ConsumableItemType=300, ConsumableItemTermId=1),
        rec(3008, "Event Small Stamina Boost", ConsumableItemType=300, ConsumableItemTermId=2),
        rec(3009, "Event Small Stamina Boost", ConsumableItemType=300, ConsumableItemTermId=3),
        rec(6064, DREAM_NAME, ConsumableItemType=200, ConsumableItemTermId=1),
        rec(6069, DREAM_NAME, ConsumableItemType=200, ConsumableItemTermId=2),
        rec(6072, DREAM_NAME, ConsumableItemType=200, ConsumableItemTermId=3),
        rec(8501, "Shard (Weekly Summons A)", ConsumableItemType=120, ConsumableItemTermId=0),
        rec(8546, "Shard (Weekly Summons A)", ConsumableItemType=120, ConsumableItemTermId=0),
        rec(9, "Hidden", ConsumableItemType=200, ConsumableItemTermId=0, name_found=False),
    ],
    "materials": [
        rec(100001, "Small Character Enhancement", MaterialType=20, RarityType=10),
        rec(311003, "Advanced Handbook", MaterialType=90, RarityType=40),
        rec(200001, "Small Weapon Enhancement", MaterialType=10, RarityType=10),
        rec(500001, "Small Fish", MaterialType=30, RarityType=10),
    ],
    "playable_costumes": [rec(10100, "Sickly Exile", character_name="Rion", RarityType=20)],
    "weapons": [
        rec(101011, "Solitary Pistol", RarityType=20, AttributeType=2),
        rec(101012, "Solitary Pistol", RarityType=20, AttributeType=5),
        rec(9018011, "Solitary Pistol", RarityType=10, AttributeType=2),
        rec(102011, "Iron Blade", RarityType=30, AttributeType=1),
    ],
    "companions": [rec(1, "Bear: Indy"), rec(99, "Test Bear")],
    "parts": [
        rec(1, "Solemnity", RarityType=10, PartsGroupId=1),
        rec(2, "Solemnity", RarityType=10, PartsGroupId=1),
        rec(6, "Solemnity", RarityType=20, PartsGroupId=1),
        rec(7, "Stray", RarityType=10, PartsGroupId=9),
    ],
    "thoughts": [
        rec(10100834, "Debris: Vigor Chunk", RarityType=40),
        rec(20100831, "Debris: Vigor Chunk", RarityType=40),
        rec(30000001, "Debris: Aegis", RarityType=30),
    ],
}
TABLES = {
    "ConsumableItemTerm": [
        {"ConsumableItemTermId": 1, "StartDatetime": NOW - 40 * DAY, "EndDatetime": NOW - 30 * DAY},
        {"ConsumableItemTermId": 2, "StartDatetime": NOW - DAY, "EndDatetime": NOW + DAY},
        {"ConsumableItemTermId": 3, "StartDatetime": NOW + 400 * DAY, "EndDatetime": NOW + 500 * DAY},
    ],
    "CatalogWeapon": [{"WeaponId": 101011}, {"WeaponId": 101012}, {"WeaponId": 102011}],
    "CatalogPartsGroup": [{"PartsGroupId": 1}],
    "CatalogThought": [{"ThoughtId": 10100834}, {"ThoughtId": 20100831}, {"ThoughtId": 30000001}],
    "CatalogCompanion": [{"CompanionId": 1}],
}


class GameData:
    @pytest.fixture(autouse=True)
    def _game_data(self, tmp_path, monkeypatch):
        self.dir = tmp_path
        names, master = self.dir / "names", self.dir / "masterdata"
        names.mkdir(), master.mkdir()
        for kind, records in NAMES.items():
            (names / f"{kind}.json").write_text(json.dumps({"records": records}))
        for table, rows in TABLES.items():
            (master / f"EntityM{table}Table.json").write_text(json.dumps(rows))
        monkeypatch.setattr(config, "NAMES_DIR", names, raising=False)
        monkeypatch.setattr(config, "MASTERDATA_DIR", master, raising=False)

    def group(self, card, name, now=NOW):
        cards = {c.name: c for c in gift.catalog(now)}
        return {g.name: g for g in cards[card].groups}[name].entries


class TestCatalog(GameData):
    def test_six_cards_in_order(self):
        assert [c.name for c in gift.catalog(NOW)] == [
            "Currency",
            "Summoning",
            "Character growth",
            "Weapon growth",
            "Collection",
            "Everyday",
        ]

    def test_no_row_repeats(self):
        for card in gift.catalog(NOW):
            for g in card.groups:
                rows = [(e.name, e.stars) for e in g.entries]  # a memoir set is listed once per rarity
                assert len(rows) == len(set(rows)), (card.name, g.name, rows)

    def test_only_named_things(self):
        assert "Hidden" not in [e.name for e in self.group("Summoning", "Summon tickets")]

    def test_gems_and_gold(self):
        got = [(e.name, e.possession_type, e.possession_id) for e in self.group("Currency", "Gems & gold")]
        assert got == [("Gems", 12, 0), ("Paid Gems", 11, 0), ("Gold", 6, 1)]

    def test_event_copy_is_the_one_usable_now(self):
        (stamina,) = self.group("Everyday", "Stamina")
        assert stamina.possession_id == 3008

    def test_event_copy_falls_back_to_latest(self):
        (stamina,) = self.group("Everyday", "Stamina", now=NOW + 600 * DAY)
        assert stamina.possession_id == 3009

    @pytest.mark.parametrize("now", [NOW, NOW + 600 * DAY])
    def test_dream_tickets_keep_all_three_boxes_regardless_of_dates(self, now):
        tickets = self.group("Summoning", "Summon tickets", now=now)
        assert [(e.possession_id, e.name) for e in tickets] == [
            (1002, "Premium Summon Ticket"),
            *[(ident, f"{event} · {DREAM_NAME}") for ident, event in DREAM_TICKETS.items()],
        ]
        assert all(r["name"] == DREAM_NAME for r in gift._names("consumables") if r["id"] in DREAM_TICKETS)

    @pytest.mark.parametrize(
        ("name", "first", "second"),
        [
            ("The Dawn Summon Ticket", (1020, "The Sun I"), (1029, "The Sun IV")),
            ("Noontide Summon Ticket", (1021, "The Sun II"), (1030, "The Sun V")),
            ("Twilight Summon Ticket", (1022, "The Sun III"), (1031, "The Sun VI")),
            ("The Gloaming Summon Ticket", (1026, "The Moon I"), (1023, "The Moon IV")),
            ("Eventide Summon Ticket", (1027, "The Moon II"), (1024, "The Moon V")),
            ("Daybreak Summon Ticket", (1028, "The Moon III"), (1025, "The Moon VI")),
            ("Mama's Choice Summon Ticket", (1201, "Happy Home"), (1202, "The Sun and the Moon")),
            ("Parrah-Noya Bronze Summons Ticket", (6029, "Run 1"), (6042, "Run 2")),
            ("Parrah-Noya Silver Summons Ticket", (6030, "Run 1"), (6043, "Run 2")),
            ("Parrah-Noya Gold Summons Ticket", (6031, "Run 1"), (6044, "Run 2")),
        ],
    )
    def test_ticket_pairs_keep_both_draws(self, name, first, second):
        records = [
            rec(ident, name, ConsumableItemType=200, ConsumableItemTermId=term if ident >= 1201 else 0)
            for term, (ident, _) in enumerate((first, second), 1)
        ]
        (config.NAMES_DIR / "consumables.json").write_text(json.dumps({"records": records}))
        expected = {ident: f"{prefix} · {name}" for ident, prefix in (first, second)}
        for now in (NOW - 35 * DAY, NOW, NOW + 600 * DAY):
            tickets = self.group("Summoning", "Summon tickets", now=now)
            assert {e.possession_id: e.name for e in tickets} == expected
        assert {i: gift._name(gift.CONSUMABLE, i) for i in expected} == expected
        assert all(r["name"] == name for r in gift._names("consumables"))

    def test_original_variation_tickets_keep_run_labels(self):
        names = {
            1007: "A. Dynast Summon Ticket",
            6001: "B. Resentful Witch Summon Ticket",
            6055: "Aurora Dynast: Bronze Summons Ticket",
            6061: "B. Resentful Witch: Bronze Summons Ticket",
        }
        records = [rec(i, name, ConsumableItemType=200, ConsumableItemTermId=1) for i, name in names.items()]
        (config.NAMES_DIR / "consumables.json").write_text(json.dumps({"records": records}))
        expected = {i: f"Run 1 · {name}" if i in (1007, 6001) else name for i, name in names.items()}
        for now in (NOW - 35 * DAY, NOW, NOW + 600 * DAY):
            tickets = self.group("Summoning", "Summon tickets", now=now)
            assert {e.possession_id: e.name for e in tickets} == expected
        assert {i: gift._name(gift.CONSUMABLE, i) for i in names} == expected
        assert {r["id"]: r["name"] for r in gift._names("consumables")} == names

    def test_sellable_coins_move_to_currency_only(self):
        coins = ["Bronze Coin", "Silver Coin", "Gold Coin", "Small Bag of Coins", "Medium Bag of Coins", "Large Bag of Coins"]
        records = [
            rec(2, "Medal", ConsumableItemType=110),
            rec(1004, "Silver Premium Summon Ticket", ConsumableItemType=200),
            *(rec(i, name, ConsumableItemType=200) for i, name in enumerate(coins, 5001)),
            rec(6030, "Parrah-Noya Silver Summons Ticket", ConsumableItemType=200),
        ]
        (config.NAMES_DIR / "consumables.json").write_text(json.dumps({"records": records}))
        currency = self.group("Currency", "Medals & coins")
        assert [(e.possession_type, e.possession_id, e.name) for e in currency] == [
            (gift.CONSUMABLE, 2, "Medal"),
            *((gift.CONSUMABLE, i, name) for i, name in enumerate(coins, 5001)),
        ]
        assert [e.possession_id for e in self.group("Summoning", "Summon tickets")] == [1004, 6030]

    def test_weapons_only_from_the_collection(self):
        names = sorted(e.name for e in self.group("Collection", "Weapons"))
        assert names == ["Iron Blade", "Solitary Pistol (Fire)", "Solitary Pistol (Water)"]

    def test_memoirs_one_per_set_and_rarity(self):
        memoirs = self.group("Collection", "Memoirs")
        assert sorted((e.name, e.stars) for e in memoirs) == [("Solemnity", 1), ("Solemnity", 2)]

    def test_same_named_debris_are_numbered(self):
        names = sorted(e.name for e in self.group("Collection", "Debris"))
        assert names == ["Debris: Aegis", "Debris: Vigor Chunk · 1", "Debris: Vigor Chunk · 2"]

    def test_one_per_gift_kinds(self):
        for card, group in (("Collection", "Characters"), ("Collection", "Companions"), ("Collection", "Debris")):
            assert all(e.one_per_gift for e in self.group(card, group)), group
        assert not any(e.one_per_gift for e in self.group("Character growth", "Enhancement"))
        assert [e.name for e in self.group("Collection", "Characters")] == ["Rion (Sickly Exile)"]
        assert [e.name for e in self.group("Collection", "Companions")] == ["Bear: Indy"]


GIFTS_SCHEMA = """CREATE TABLE user_gifts (user_id INTEGER NOT NULL, user_gift_uuid TEXT NOT NULL, is_received INTEGER NOT NULL DEFAULT 0,
    possession_type INTEGER NOT NULL DEFAULT 0, possession_id INTEGER NOT NULL DEFAULT 0, count INTEGER NOT NULL DEFAULT 0,
    grant_datetime INTEGER NOT NULL DEFAULT 0, description_gift_text_id INTEGER NOT NULL DEFAULT 0, equipment_data BLOB,
    expiration_datetime INTEGER, received_datetime INTEGER, PRIMARY KEY (user_id, user_gift_uuid))"""


class TestSending(GameData):
    @pytest.fixture(autouse=True)
    def _sending(self, _game_data, monkeypatch):
        self.db = self.dir / "game.db"
        with sqlite3.connect(self.db) as db:
            db.execute(GIFTS_SCHEMA)
            rows = [
                (1, "a", 0, 5, 100001, 3, NOW, 90000, None),
                (1, "b", 1, 5, 100001, 9, NOW, 90000, None),
                (1, "c", 0, 6, 1002, 1, NOW - 1, 1, None),
                (1, "d", 0, 6, 1002, 1, NOW, 1, NOW - DAY),
                (2, "e", 0, 5, 100001, 4, NOW, 90000, None),
            ]
            db.executemany(
                "INSERT INTO user_gifts (user_id, user_gift_uuid, is_received, possession_type, possession_id, count,"
                " grant_datetime, description_gift_text_id, expiration_datetime) VALUES (?,?,?,?,?,?,?,?,?)",
                rows,
            )
        (self.dir / "masterdata" / "EntityMGiftTextTable.json").write_text(
            json.dumps([{"GiftTextId": 90000, "LanguageType": 2, "Text": "x"}])
        )
        self.calls = []

        def shim(payload, **_):
            self.calls.append(payload)
            return {"ok": True, "applied": 7 if payload["action"] == "gift_room" else payload["count"]}

        self.backups = []
        monkeypatch.setattr(config, "GAME_DB_PATH", self.db, raising=False)
        monkeypatch.setattr(gift, "_shim", shim)
        monkeypatch.setattr(gift, "_backup", lambda: self.backups.append(1))
        monkeypatch.setattr(gift, "_master", lambda: "/master.bin.e")

    def test_waiting_lists_only_bunker_gifts(self):
        waiting = gift.waiting(1)
        assert [(w["possession_type"], w["possession_id"], w["count"]) for w in waiting] == [(5, 100001, 3)]
        assert waiting[0]["name"] == "Small Character Enhancement"
        assert gift.waiting_count(1, now_ms=NOW) == 2  # every unclaimed, unexpired gift

    def test_waiting_dream_tickets_match_the_picker(self):
        with sqlite3.connect(self.db) as db:
            db.executemany(
                "INSERT INTO user_gifts (user_id, user_gift_uuid, possession_type, possession_id, count, description_gift_text_id) "
                "VALUES (1, ?, 6, ?, 1, 90000)",
                [(str(ident), ident) for ident in DREAM_TICKETS],
            )
        pending = {g["possession_id"]: g["name"] for g in gift.waiting(1) if g["possession_type"] == gift.CONSUMABLE}
        assert pending == {ident: f"{event} · {DREAM_NAME}" for ident, event in DREAM_TICKETS.items()}

    def test_send_passes_the_request_to_the_shim(self):
        gift.send(1, 5, 100001, 3)
        assert self.calls == [
            {
                "action": "send_gift",
                "db_path": str(self.db),
                "master_data_path": "/master.bin.e",
                "user_id": 1,
                "possession_type": 5,
                "possession_id": 100001,
                "count": 3,
            }
        ]
        assert self.backups == [1]

    def test_room_comes_from_the_shim(self):
        assert gift.room(1, 5, 100001) == 7
        assert self.calls[0]["action"] == "gift_room"
        assert self.backups == []  # reading only

    def test_without_gift_text_the_first_gift_adds_it(self, monkeypatch):
        (self.dir / "masterdata" / "EntityMGiftTextTable.json").write_text(json.dumps([{"GiftTextId": 1, "LanguageType": 2, "Text": "x"}]))
        assert not gift.has_gift_text()
        added = []
        monkeypatch.setattr(gift, "_add_gift_text_to_game", lambda: added.append(1))
        assert gift.send(1, 5, 100001, 3)  # the game must reload its data
        assert added == [1]
        assert [c["action"] for c in self.calls] == ["send_gift"]
        added.clear()
        (self.dir / "masterdata" / "EntityMGiftTextTable.json").write_text(
            json.dumps([{"GiftTextId": 90000, "LanguageType": 2, "Text": "x"}])
        )
        assert not gift.send(1, 5, 100001, 3)  # already there: the game plays on
        assert added == []

    def test_routes(self, monkeypatch):
        app = FastAPI()
        app.include_router(gift.router)
        c = TestClient(app)
        r = c.post("/gift/send", json={"user": 1, "possession_type": 5, "possession_id": 100001, "count": 3})
        assert (r.status_code, r.json()) == (200, {"ok": True})
        assert r.headers.get("x-bunker-keep-playing") == "1"
        with monkeypatch.context() as patch_send:  # the gift text was just added
            patch_send.setattr(gift, "send", lambda *a: True)
            r = c.post("/gift/send", json={"user": 1, "possession_type": 5, "possession_id": 100001, "count": 3})
        assert r.status_code == 200
        assert r.headers.get("x-bunker-keep-playing") is None  # back to the title screen to load it
        assert c.get("/gift/room", params={"user": 1, "type": 5, "id": 100001}).json() == {"room": 7}
        assert c.get("/gift/waiting-count", params={"user": 1}).json()["count"] == 2
        half = c.post("/gift/send", json={"user": 1, "possession_type": 5, "possession_id": 100001, "count": 2.5})
        assert half.status_code == 400  # not cut down to 2
        bad = c.post("/gift/send", json={"user": 1, "possession_type": 5, "possession_id": 100001})
        assert bad.status_code == 400
        assert not bad.json()["ok"]


# behind the title's info icon (_info.html), escaped as the macro writes it
INTRO = (
    '<details class="info"><summary aria-label="More information">i</summary><div>Send yourself anything the game can hold, '
    "then claim it from the game&#39;s Gift Box. It shows there after your next action.</div></details>"
)


class TestPage(TestSending):
    @pytest.fixture
    def page(self, _sending, monkeypatch):
        def render():
            app = FastAPI()
            app.include_router(gift.router)
            with monkeypatch.context() as patch_now:
                patch_now.setattr(gift, "game_now", lambda: NOW)
                return TestClient(app).get("/gift", params={"user": 1}).text

        return render

    def test_page_has_the_six_cards_and_the_intro(self, page):
        html = page()
        assert INTRO in html
        positions = [
            html.index(f'data-card="{name}"')
            for name in ("Currency", "Summoning", "Character growth", "Weapon growth", "Collection", "Everyday")
        ]
        assert positions == sorted(positions)
        assert 'class="giftbox"' not in html  # no in-game preview
        assert "Small Character Enhancement ×3" in html  # waiting in the Gift Box
        assert 'id="send"' in html

    def test_owned_and_waiting_debris_are_marked(self, monkeypatch):
        with sqlite3.connect(self.db) as db:
            db.execute(
                "INSERT INTO user_gifts (user_id, user_gift_uuid, is_received, possession_type, possession_id, count,"
                " grant_datetime, description_gift_text_id) VALUES (1, 'w', 0, 14, 20100831, 1, 1, 90000)"
            )
        with monkeypatch.context() as patch_owned:
            patch_owned.setattr(gift, "_owned_debris", lambda user: {30000001})
            cards = gift.page_cards(1)
        debris = {
            e["possession_id"]: e
            for e in next(g for g in next(c for c in cards if c["name"] == "Collection")["groups"] if g["name"] == "Debris")["entries"]
        }
        assert debris[30000001]["blocked"] == "Owned"
        assert debris[20100831]["blocked"] == "In Gift Box"
        assert debris[10100834]["blocked"] == ""

    @pytest.mark.parametrize(("width", "height"), [(320, 568), (390, 844), (844, 390), (1280, 720)])
    def test_gift_search_and_waiting_buttons_clear_the_header(self, page_factory, width, height):
        web = ROOT / "overlays/python/web"
        env = jinja2.Environment(loader=jinja2.FileSystemLoader(web / "templates"), autoescape=True)
        bunker_text.install(env)
        request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()), state=SimpleNamespace(visual=True), cookies={})
        html = env.get_template("gift.html").render(
            request=request, active="gift", user=1, players=[(1, "Test")], cards=gift.page_cards(1), ready=True, waiting=gift.waiting(1)
        )
        page = page_factory(viewport={"width": width, "height": height})

        def respond(route):
            path = urlparse(route.request.url).path
            if path == "/gift":
                route.fulfill(body=html, content_type="text/html")
            elif path.startswith("/static/") and (web / path[1:]).is_file():
                route.fulfill(path=str(web / path[1:]))
            else:
                route.fulfill(json={"room": 10, "rows": {}})

        page.route("**/*", respond)
        page.goto("http://bunker.test/gift")
        page.locator(".gf-work").wait_for()
        if page.locator(".gf-find").is_visible():
            page.locator(".gf-find").click()
        page.locator(".gf-work input[type=search]").fill(DREAM_NAME)
        assert page.locator(".gf-row").count() == 3
        for waiting in (False, True):
            if waiting:
                page.locator(".gf-show").click()
            page.evaluate("window.scrollTo(0,0)")
            gaps = page.locator(".gf-back").evaluate("""button => {
                const rect = button.getBoundingClientRect();
                return [rect.top - document.querySelector('.v-head').getBoundingClientRect().bottom,
                        button.parentElement.getBoundingClientRect().bottom - rect.bottom];
            }""")
            assert min(gaps) >= 5

    def test_costume_copies_require_an_exchange(self):
        with sqlite3.connect(self.db) as db:
            db.execute("CREATE TABLE user_costumes (user_id INTEGER, costume_id INTEGER)")
            db.execute("INSERT INTO user_costumes VALUES (1, 10100)")
            db.execute(
                "INSERT INTO user_gifts (user_id, user_gift_uuid, possession_type, possession_id, count,"
                " description_gift_text_id) VALUES (2, 'w', 1, 10100, 1, 90000)"
            )

        def costume(user):
            return next(e for c in gift.page_cards(user) for g in c["groups"] for e in g["entries"] if e["possession_type"] == gift.COSTUME)

        assert costume(1)["blocked"] == "Owned"
        assert costume(2)["blocked"] == "In Gift Box"
        assert costume(3)["blocked"] == ""
        assert costume(3)["no_exchange"]
        table = "EntityMCostumeDuplicationExchangePossessionGroupTable.json"
        (self.dir / "masterdata" / table).write_text(json.dumps([{"CostumeId": 10100}]))
        assert costume(1)["blocked"] == ""
        assert "no_exchange" not in costume(2)

    def test_the_page_refuses_rather_than_trims(self, page):
        html = page()
        assert "Math.min(" not in html[html.index('$("send").addEventListener') :]  # pagination uses Math.min
        assert "Too many: up to" in html
        assert "const sending = chosen" in html  # the item named after a send is the one sent

    def test_without_gift_text_the_page_works_as_usual(self, page):
        (self.dir / "masterdata" / "EntityMGiftTextTable.json").write_text("[]")
        html = page()
        assert "Apply a content preset" not in html
        assert 'id="send"' in html
        assert "sends the game back to its title screen" in html  # the first gift says so

    def test_nav_and_editors_link_to_gift(self):
        templates = ROOT / "overlays/python/web/templates"
        assert 'href="/gift"' in (templates / "base.html").read_text(encoding="utf-8")
        # and the Programs page's grid, which needs a save like the editors (as the player sees it, in English)
        env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(templates)), autoescape=True)
        bunker_text.install(env)
        home = env.get_template("index.html").render(game_db_exists=True, active="home", message="", error="")
        assert re.search(r'<a href="/gift">Gift <span>Send yourself anything', home)
        for name in ("user_items.html", "user_costumes.html", "user_weapons.html"):
            assert "/gift/waiting-count" in (templates / name).read_text(encoding="utf-8"), name


class TestCategoryButtons:
    def test_words_are_never_split(self):
        # Six forced columns split "Currency" into CURRE/NCY: the grid fits as many as fit, each a word wide.
        page = (Path(__file__).resolve().parents[2] / "overlays/python/web/templates/gift.html").read_text(encoding="utf-8")
        assert ".gift-cats{display:grid;grid-template-columns:repeat(auto-fill,minmax(9.5em,1fr))" in page
        card = page[page.index(".gift-card{") :]
        card = card[: card.index("}")]
        assert "break-word" not in card
        assert "hyphens:manual" in card
