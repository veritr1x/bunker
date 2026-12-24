#!/usr/bin/env python3
"""Pod Programs › Language, the page.

Needs the prepared Tools sources (scripts/prepare.py), like test_display.py.
"""

import contextlib
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

import android_challenges
import android_language
import android_runtime
import bunker_language
import bunker_text
from fastapi import FastAPI
from fastapi.testclient import TestClient

from web import config


def pack(language="pt-BR", name="Português"):
    return json.dumps({"format": 1, "language": language, "name": name, "version": "1", "game": {"a": "x"}}, ensure_ascii=False).encode()


class TestLanguagePage:
    @pytest.fixture(autouse=True)
    def _language_page(self, tmp_path):
        with contextlib.ExitStack() as stack:
            base = tmp_path
            saved = (config.ASSETS_DIR, config.REVISIONS_DIR, config.DATA_DIR)
            stack.callback(
                lambda: (
                    setattr(config, "ASSETS_DIR", saved[0]),
                    setattr(config, "REVISIONS_DIR", saved[1]),
                    setattr(config, "DATA_DIR", saved[2]),
                )
            )
            config.DATA_DIR = base / "tools"
            config.ASSETS_DIR = base / "server" / "assets"
            config.REVISIONS_DIR = config.ASSETS_DIR / "revisions"
            (config.REVISIONS_DIR / "0" / "assetbundle" / "text" / "en").mkdir(parents=True)
            self.translation = base / "server" / "translation"
            saved_shipped = android_language.SHIPPED
            stack.callback(lambda: setattr(android_language, "SHIPPED", saved_shipped))
            android_language.SHIPPED = base / "shipped"  # not the app's own shipped packs
            app = FastAPI()
            app.include_router(android_language.router)
            self.client = TestClient(app, follow_redirects=False)
            yield

    def load(self, data=None):
        return self.client.post("/language/load", files={"pack": ("pack.json", data or pack(), "application/json")})

    def test_pack_preview_is_read_only(self):
        assert "/language/preview" in android_runtime.LIVE_SAFE
        self.load()
        before = (self.translation / "packs" / "pt-BR.json").read_bytes()
        for body in [pack(name="Replacement"), b"not json"]:
            response = self.client.post("/language/preview", files={"pack": ("test.json", body, "application/json")})
            assert response.headers.get("x-bunker-unchanged") == "1"
            if body.startswith(b"{"):
                assert response.json()["texts"] == 1
                assert response.json()["name"] == "Replacement"
            else:
                assert "error" in response.json()
        assert (self.translation / "packs" / "pt-BR.json").read_bytes() == before
        assert not (self.translation / "active.json").exists()

    def test_choice_reloads_texts(self):
        data = json.dumps(
            {"format": 1, "language": "pt-BR", "name": "P", "version": "1", "game": {}, "bunker": {"common.close": "Fechar"}}
        ).encode()
        try:
            self.load(data)
            self.client.post("/language", data={"choice": "loaded:pt-BR"})
            assert bunker_text.t("common.close") == "Fechar"
            # The reusable panel script reads the current choice from each fresh document.
            assert 'data-language="loaded:pt-BR"' in self.client.get("/language").text
            self.client.post("/language", data={"choice": "en"})
            assert bunker_text.t("common.close") == "Close"
            assert 'data-language="en"' in self.client.get("/language").text
        finally:
            bunker_text.use(None)

    def test_page_lists_english_and_packs(self):
        self.load()
        page = self.client.get("/language")
        assert page.status_code == 200
        assert "English" in page.text
        assert "Português" in page.text
        assert "1 text (" in page.text

    def test_explanations_render_behind_an_info_icon(self):
        page = self.client.get("/language").text
        # the page's intro sits in its title, the pack note beside the file input: closed until tapped
        assert re.search(
            r'<h1 data-side data-language="en" data-supported="1" data-texts="\d+" data-pack-limit="\d+">'
            r'Language<details class="info"><summary aria-label="More information">i</summary>'
            r"<div>Keep the game set to English: a pack replaces its English text\.[^<]*</div></details></h1>",
            page,
        )
        assert 'required><details class="info"><summary aria-label="More information">i</summary><div>A .json pack' in page
        assert '<details class="info" open' not in page
        assert "details.info > summary" in page  # styled by base.html

    def test_choose_writes_active(self):
        self.load()
        response = self.client.post("/language", data={"choice": "loaded:pt-BR"})
        assert response.status_code == 303
        assert "message=" in response.headers["location"]
        assert (self.translation / "active.json").is_file()

    def test_load_rejects_a_bad_file(self):
        response = self.load(b"nope")
        assert response.status_code == 303
        assert "error=Not+a+language+pack" in response.headers["location"]
        assert not (any((self.translation / "packs").glob("*.json")) if (self.translation / "packs").exists() else False)

    def test_remove(self):
        self.load()
        self.client.post("/language", data={"choice": "loaded:pt-BR"})
        response = self.client.post("/language/remove", data={"language": "pt-BR"})
        assert "message=" in response.headers["location"]
        assert not (self.translation / "active.json").exists()

    def test_loading_leaves_the_game_alone(self):
        assert "/language/load" in android_runtime.LIVE_SAFE

    def test_removing_a_pack_not_in_use_changes_nothing(self):
        self.load()
        self.load(pack(language="pl", name="Polski"))
        self.client.post("/language", data={"choice": "loaded:pt-BR"})
        response = self.client.post("/language/remove", data={"language": "pl"})
        assert response.headers.get("x-bunker-unchanged") == "1"
        response = self.client.post("/language/remove", data={"language": "pt-BR"})
        assert response.headers.get("x-bunker-unchanged") is None
        assert "English" in response.headers["location"]

    def test_counts_read_as_words(self):
        self.load()
        self.client.post("/language", data={"choice": "loaded:pt-BR"})
        self.status('{"state":"ready","language":"pt-BR","name":"Português","version":"1","bundles":1}')
        page = self.client.get("/language").text
        assert "1 text (" in page
        assert "1 texts" not in page
        assert "1 text file translated" in page

    def test_save_with_nothing_chosen_explains(self):
        response = self.client.post("/language", data={})
        assert response.status_code == 303
        assert "error=" in response.headers["location"]
        assert response.headers.get("x-bunker-unchanged") == "1"

    def test_a_failed_rebuild_keeps_the_last_choice_and_can_be_retried(self, monkeypatch):
        # The game data could not take the language (a full disk…): the choice goes back, the page says so, and
        # choosing the language in use again tries the game data again.
        def fail_reapply():
            raise OSError("disk full")

        self.load()
        with monkeypatch.context() as patch_reapply:
            patch_reapply.setattr(android_challenges, "reapply_texts", fail_reapply)
            response = self.client.post("/language", data={"choice": "loaded:pt-BR"})
        assert response.status_code == 303
        assert "error=" in response.headers["location"]
        assert "disk+full" in response.headers["location"]
        assert not (self.translation / "active.json").exists()  # English, as before
        self.client.post("/language", data={"choice": "loaded:pt-BR"})
        reapply_calls = []

        def reapply():
            reapply_calls.append(1)
            return True

        with monkeypatch.context() as patch_reapply:
            patch_reapply.setattr(android_challenges, "reapply_texts", reapply)
            response = self.client.post("/language", data={"choice": "loaded:pt-BR"})  # in use: the game data is tried again
        assert reapply_calls == [1]
        assert response.headers.get("x-bunker-unchanged") is None  # it changed the game data: the game reloads

    def test_saving_the_current_choice_changes_nothing(self):
        response = self.client.post("/language", data={"choice": "en"})
        assert response.headers.get("x-bunker-unchanged") == "1"
        self.load()
        response = self.client.post("/language", data={"choice": "loaded:pt-BR"})
        assert response.headers.get("x-bunker-unchanged") is None

    def test_unsupported_client_can_go_back_to_english(self):
        self.load()
        self.client.post("/language", data={"choice": "loaded:pt-BR"})
        (config.REVISIONS_DIR / "0" / "assetbundle" / "text" / "en").rmdir()
        response = self.client.post("/language", data={"choice": "en"})
        assert "message=" in response.headers["location"]
        assert not (self.translation / "active.json").exists()

    def test_update_brings_in_a_revised_shipped_pack(self):
        shipped = android_language.SHIPPED
        saved = bunker_language.SHIPPED_DIR
        bunker_language.SHIPPED_DIR = shipped  # what the launchers' update reads
        try:
            shipped.mkdir(parents=True)
            (shipped / "pl.json").write_bytes(pack(language="pl", name="Polski"))
            self.client.post("/language", data={"choice": "shipped:pl"})
            revised = pack(language="pl", name="Polski 2")
            (shipped / "pl.json").write_bytes(revised)  # the next Bunker build
            android_runtime.refresh_language()  # update_data, before the server starts
            assert (self.translation / "active.json").read_bytes() == revised
        finally:
            bunker_language.SHIPPED_DIR = saved

    def status(self, text):
        self.translation.mkdir(parents=True, exist_ok=True)
        (self.translation / "status.json").write_text(text, encoding="utf-8")

    def test_status_of_another_pack_says_the_choice_waits(self):
        # Português was applied; with the game closed the player then chose English, then Polski
        self.status('{"state":"ready","language":"pt-BR","name":"Português","version":"1","bundles":1}')
        self.load()
        self.client.post("/language", data={"choice": "loaded:pt-BR"})
        self.client.post("/language", data={"choice": "en"})
        page = self.client.get("/language").text
        assert "Ready: Português" not in page
        assert "applies the next time Lunar Tear starts" in page
        self.load(pack(language="pl", name="Polski"))
        self.client.post("/language", data={"choice": "loaded:pl"})
        page = self.client.get("/language").text
        assert "Ready: Português" not in page
        assert "applies the next time Lunar Tear starts" in page

    def test_status_of_the_chosen_pack_is_shown(self):
        self.load()
        self.client.post("/language", data={"choice": "loaded:pt-BR"})
        self.status('{"state":"ready","language":"pt-BR","name":"Português","version":"1","bundles":1}')
        assert "Ready: Português" in self.client.get("/language").text

    def test_unreadable_pack_is_said_plainly(self):
        self.status('{"state":"failed","error":"pack format 2 is not supported"}')
        (self.translation / "active.json").write_text('{"format":2}')  # put there by hand: the page cannot list it
        page = self.client.get("/language").text
        assert "The chosen pack could not be read: pack format 2 is not supported." in page
        assert "tried again" not in page
        assert "the pack could not" not in page

    def test_status_is_shown(self):
        self.load()
        self.client.post("/language", data={"choice": "loaded:pt-BR"})
        self.status('{"state":"building","language":"pt-BR","name":"Português","version":"1"}')
        assert "Building Português" in self.client.get("/language").text
        self.status('{"state":"failed","language":"pt-BR","name":"Português","version":"1","error":"no space left on device"}')
        page = self.client.get("/language").text
        assert "Português could not be applied: no space left on device" in page

    def test_japanese_text_and_pending_list(self):
        root = config.REVISIONS_DIR / "0" / "assetbundle" / "text"
        (root / "en").rmdir()
        (root / "ja").mkdir()
        self.load()
        response = self.client.post("/language", data={"choice": "loaded:pt-BR"})
        assert "message=" in response.headers["location"]
        assert "Japanese (original)" in self.client.get("/language").text
        (root / "en").mkdir()  # same dump as Global, server knows the active master
        self.status('{"state":"ready","sourceLanguage":"ja","language":"pt-BR","version":"1","pendingList":true}')
        page = self.client.get("/language").text
        assert "Japanese (original)" in page
        assert 'data-original="ja"' in page
        assert "Return to the title screen" in page
        self.status('{"state":"ready","language":"pt-BR","version":"1","packHash":"stale"}')
        assert "Ready:" not in self.client.get("/language").text

    def test_unsupported_client(self):
        (config.REVISIONS_DIR / "0" / "assetbundle" / "text" / "en").rmdir()
        self.load()
        assert "Import game files with English or Japanese text" in self.client.get("/language").text
        response = self.client.post("/language", data={"choice": "loaded:pt-BR"})
        assert "error=" in response.headers["location"]
        assert not (self.translation / "active.json").exists()

    def test_platform_tree_is_supported(self):
        (config.REVISIONS_DIR / "0" / "assetbundle" / "text" / "en").rmdir()
        (config.REVISIONS_DIR / "0" / "ios" / "assetbundle" / "text" / "en").mkdir(parents=True)
        assert "not supported" not in self.client.get("/language").text


class TestProgramsPage:
    def test_programs_page_links_language(self):
        index = (ROOT / "overlays/python/web/templates/index.html").read_text(encoding="utf-8")
        assert 'program("/language"' in index

    def test_side_menu_links_language(self):
        assert 'href="/language"' in (ROOT / "overlays/python/web/templates/base.html").read_text(encoding="utf-8")
