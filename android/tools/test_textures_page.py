#!/usr/bin/env python3
"""Pod Programs › Texture packs, the page.

Needs fastapi, jinja2 and httpx (the Android Python requirements) and the prepared Tools sources
(scripts/prepare.py), like test_language_page.py; skipped without them.
"""
from pathlib import Path
import re, sys, tempfile, unittest
from urllib.parse import parse_qs, urlparse

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "android/app/src/main/python"))

try:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from web import config
except ImportError:  # fastapi, or the prepared sources (web/)
    FastAPI = None
if FastAPI is not None:
    import android_runtime
    import android_textures
    import bunker_text
else:
    android_textures = None

GIB = 1 << 30


def pack(id="ui-2x", name="UI art 2×", on=False, scale=2, size=1_900_000_000, builds=(("android", "ok"),), version="1", about="Menus at twice the size."):
    return {"id": id, "name": name, "version": version, "about": about, "scale": scale, "size": size, "on": on,
            "builds": [{"platform": platform, "state": state} for platform, state in builds]}


class Bridge:
    """Stands for the server's pack requests (android_runtime.PACKS): records them, answers as told."""

    def __init__(self):
        self.requests = []
        self.packs = []
        self.memory = 8 * GIB
        self.adding = {"running": False, "id": "", "name": "", "done": 0, "total": 0, "finished": False, "error": None}
        self.answers = {}
        self.staged = None

    def __call__(self, request):
        self.requests.append(request)
        op = request["op"]
        if op in self.answers:
            return self.answers[op]
        if op == "list":
            return {"ok": True, "packs": self.packs, "memory": self.memory, "import": self.adding, "staged": self.staged}
        if op == "progress":
            return {"ok": True, **self.adding}
        return {"ok": True}

    def sent(self, op):
        return [r for r in self.requests if r["op"] == op]


@unittest.skipIf(android_textures is None, "needs fastapi and the prepared sources")
class TexturesPageTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        saved = config.DATA_DIR
        self.addCleanup(lambda: setattr(config, "DATA_DIR", saved))
        config.DATA_DIR = Path(self.dir.name) / "tools"
        config.DATA_DIR.mkdir()
        self.bridge = Bridge()
        before = android_runtime.PACKS
        self.addCleanup(lambda: setattr(android_runtime, "PACKS", before))
        android_runtime.PACKS = self.bridge
        self.app = FastAPI()
        self.app.include_router(android_textures.router)
        self.client = TestClient(self.app, follow_redirects=False)

    def query(self, response):
        self.assertEqual(response.status_code, 303, response.text)
        location = urlparse(response.headers["location"])
        self.assertEqual(location.path, "/textures")
        return {k: v[0] for k, v in parse_qs(location.query).items()}

    def test_visual_pack_list_uses_server_sizes_and_matches_the_original_forms(self):
        @self.app.middleware("http")
        async def design(request, call_next):
            request.state.visual = request.cookies.get("lunar_design") == "new"
            return await call_next(request)

        self.bridge.packs = [pack(on=True), pack("entry", "Decorations", size=100_000_000),
                             pack("other", "Unusable", size=0, builds=(("ios", "wrong_game_files"),))]
        original = self.client.get("/textures").text
        self.client.cookies.set("lunar_design", "new")
        page = self.client.get("/textures").text
        self.assertIn('data-active="1"', page)
        self.assertIn('data-bytes="1900000000"', page)
        self.assertIn('data-on="0" data-fits="0"', page)
        self.assertNotIn('data-active="1"', original)
        forms = lambda source: re.findall(r'<form action="/textures/.*?</form>', source, re.S)
        self.assertGreaterEqual(len(forms(original)), 7)
        self.assertEqual(forms(page), forms(original))
        self.assertIn("/static/js/textures.js", page)
        self.assertNotIn("/static/js/textures.js", original)

    def test_page_lists_packs(self):
        self.bridge.packs = [pack(on=True), pack("chars-2x", "3D characters 2×", size=3_400_000_000)]
        page = self.client.get("/textures")
        self.assertEqual(page.status_code, 200)
        for text in ("UI art 2×", "3D characters 2×", "Menus at twice the size.", "1.9 GB", "3.4 GB"):
            self.assertIn(text, page.text)
        # The pack that is on can be switched off, the other on.
        self.assertRegex(page.text, r'name="id" value="ui-2x">\s*<input type="hidden" name="on" value="0">')
        self.assertRegex(page.text, r'name="id" value="chars-2x">\s*<input type="hidden" name="on" value="1">')
        self.assertEqual(self.bridge.sent("list"), [{"op": "list"}])

    def test_sizes_are_written_as_the_launcher_writes_them(self):
        # 1000-based, one decimal under 100, whole from there (BunkerText.size, test_launcher_text.Sizes).
        for size, text in ((0, "1 KB"), (1_400_000, "1.4 MB"), (99_940_000, "99.9 MB"), (350_000_000, "350 MB"),
                           (8_200_000_000, "8.2 GB"), (120_000_000_000, "120 GB")):
            self.assertEqual(android_textures.size_text(size), text)

    def test_page_without_the_bridge_says_unavailable(self):
        android_runtime.PACKS = None
        page = self.client.get("/textures")
        self.assertEqual(page.status_code, 200)
        self.assertIn(bunker_text.t("pods.textures.unavailable"), page.text)
        self.assertNotIn("<form", page.text)

    def test_state_and_error_are_words(self):
        self.bridge.packs = [pack(builds=(("android", "wrong_game_files"),))]
        self.bridge.adding = dict(self.bridge.adding, id="x", name="X", error={"code": "bad_file", "detail": "aaa111"})
        page = self.client.get("/textures").text
        self.assertIn(bunker_text.t("pods.textures.state.wrong_game_files"), page)
        self.assertIn(bunker_text.t("pods.textures.error.bad_file"), page)
        self.assertNotIn("wrong_game_files", page)
        self.assertNotIn("bad_file", page)

    def test_a_pack_that_does_not_fit_cannot_be_switched_on(self):
        self.bridge.packs = [pack(builds=(("android", "wrong_game_files"),))]
        self.assertNotIn('action="/textures/switch"', self.client.get("/textures").text)

    def test_a_host_shows_each_platform(self):
        self.app.state.served = True
        self.bridge.packs = [pack(builds=(("android", "ok"), ("ios", "wrong_platform")))]
        page = self.client.get("/textures").text
        self.assertIn(bunker_text.t("pods.textures.platform.android"), page)
        self.assertIn(bunker_text.t("pods.textures.platform.ios"), page)
        self.assertIn(bunker_text.t("pods.textures.state.wrong_platform"), page)

    def test_switch_on_sends_enable_and_redirects(self):
        self.bridge.answers["enable"] = {"ok": True, "changed": True}
        response = self.client.post("/textures/switch", data={"id": "ui-2x", "on": "1"})
        self.assertIn("message", self.query(response))
        self.assertEqual(self.bridge.sent("enable"), [{"op": "enable", "id": "ui-2x", "on": True}])
        self.assertNotIn("x-bunker-unchanged", response.headers)

    def test_switch_off_sends_enable_false(self):
        self.bridge.answers["enable"] = {"ok": True, "changed": True}
        self.client.post("/textures/switch", data={"id": "ui-2x", "on": "0"})
        self.assertEqual(self.bridge.sent("enable"), [{"op": "enable", "id": "ui-2x", "on": False}])

    def test_switch_that_changes_nothing_leaves_the_game(self):
        self.bridge.answers["enable"] = {"ok": True, "changed": False}
        response = self.client.post("/textures/switch", data={"id": "ui-2x", "on": "1"})
        self.assertEqual(response.headers.get("x-bunker-unchanged"), "1")

    def test_remove_of_an_enabled_pack_returns_to_title(self):
        self.bridge.answers["remove"] = {"ok": True, "was_on": True}
        response = self.client.post("/textures/remove", data={"id": "ui-2x"})
        self.assertIn("message", self.query(response))
        self.assertEqual(self.bridge.sent("remove"), [{"op": "remove", "id": "ui-2x"}])
        self.assertNotIn("x-bunker-unchanged", response.headers)
        self.assertNotIn("x-bunker-keep-playing", response.headers)

    def test_remove_of_an_off_pack_keeps_playing(self):
        self.bridge.answers["remove"] = {"ok": True, "was_on": False}
        response = self.client.post("/textures/remove", data={"id": "ui-2x"})
        self.assertEqual(response.headers.get("x-bunker-keep-playing"), "1")
        self.assertIn("message", self.query(response))

    def test_remove_of_an_off_pack_the_game_still_holds_says_when_its_files_go(self):
        self.bridge.answers["remove"] = {"ok": True, "was_on": False, "kept": True}
        response = self.client.post("/textures/remove", data={"id": "ui-2x"})
        self.assertEqual(response.headers.get("x-bunker-keep-playing"), "1")
        self.assertEqual(self.query(response)["message"], "Pack removed. Its files are deleted when the game next starts.")
        self.bridge.answers["remove"] = {"ok": True, "was_on": False}
        response = self.client.post("/textures/remove", data={"id": "ui-2x"})
        self.assertEqual(self.query(response)["message"], "Pack removed.")

    def test_packs_that_are_on_can_be_moved_in_their_order(self):
        self.bridge.packs = [pack("a", "Pack A", on=True), pack("b", "Pack B", on=True), pack("c", "Pack C", on=True), pack("d", "Pack D")]
        page = self.client.get("/textures").text
        self.assertIn("Where two packs change the same file, the one lower in this list is used.", page)
        moves = re.findall(r'action="/textures/move" method="post">\s*<input type="hidden" name="id" value="(\w+)">\s*<input type="hidden" name="by" value="(-?1)">', page)
        # The first cannot go earlier, the last cannot go later, a pack that is off has no place in the order.
        self.assertEqual(moves, [("a", "1"), ("b", "-1"), ("b", "1"), ("c", "-1")])

    def test_one_pack_on_has_no_order_to_change(self):
        self.bridge.packs = [pack("a", "Pack A", on=True), pack("d", "Pack D")]
        page = self.client.get("/textures").text
        self.assertNotIn("/textures/move", page)
        self.assertNotIn("the one lower in this list is used", page)

    def test_a_move_returns_the_game_to_its_title(self):
        self.bridge.answers["move"] = {"ok": True, "changed": True}
        response = self.client.post("/textures/move", data={"id": "b", "by": "-1"})
        self.assertEqual(self.bridge.sent("move"), [{"op": "move", "id": "b", "by": -1}])
        self.assertIn("message", self.query(response))
        self.assertNotIn("x-bunker-unchanged", response.headers)
        self.assertNotIn("/textures/move", android_runtime.LIVE_SAFE)

    def test_a_move_that_changes_nothing_leaves_the_game(self):
        self.bridge.answers["move"] = {"ok": True, "changed": False}
        response = self.client.post("/textures/move", data={"id": "b", "by": "1"})
        self.assertEqual(response.headers.get("x-bunker-unchanged"), "1")

    def test_a_move_by_anything_but_one_place_is_not_sent(self):
        response = self.client.post("/textures/move", data={"id": "b", "by": "5"})
        self.assertIn("error", self.query(response))
        self.assertEqual(self.bridge.sent("move"), [])

    def test_which_changes_stop_the_game(self):
        for path in ("/textures/add-link", "/textures/upload", "/textures/upload/finish", "/textures/upload/discard",
                     "/textures/cancel", "/textures/discard"):
            self.assertIn(path, android_runtime.LIVE_SAFE)
        for path in ("/textures/switch", "/textures/remove"):
            self.assertNotIn(path, android_runtime.LIVE_SAFE)

    def test_add_link_starts_the_import(self):
        response = self.client.post("/textures/add-link", data={"url": " https://example.org/pack.zip "})
        self.assertNotIn("error", self.query(response))
        self.assertEqual(self.bridge.sent("add_link"), [{"op": "add_link", "url": "https://example.org/pack.zip"}])

    def test_upload_appends_in_order(self):
        upload = config.DATA_DIR / "texture-pack-upload.zip"
        first = self.client.post("/textures/upload", params={"offset": 0}, content=b"first ")
        self.assertEqual(first.json(), {"size": 6})
        second = self.client.post("/textures/upload", params={"offset": 6}, content=b"second")
        self.assertEqual(second.json(), {"size": 12})
        self.assertEqual(upload.read_bytes(), b"first second")
        wrong = self.client.post("/textures/upload", params={"offset": 3}, content=b"x")
        self.assertEqual(wrong.status_code, 409)
        self.assertEqual(upload.read_bytes(), b"first second")
        again = self.client.post("/textures/upload", params={"offset": 0}, content=b"new")
        self.assertEqual(again.json(), {"size": 3})
        self.assertEqual(upload.read_bytes(), b"new")

    def test_upload_finish_sends_add_file_with_delete(self):
        self.client.post("/textures/upload", params={"offset": 0}, content=b"zip bytes")
        response = self.client.post("/textures/upload/finish")
        self.assertNotIn("error", self.query(response))
        self.assertEqual(self.bridge.sent("add_file"),
                         [{"op": "add_file", "path": str(config.DATA_DIR / "texture-pack-upload.zip"), "delete": True}])

    def test_upload_finish_without_an_upload_is_refused(self):
        self.assertIn("error", self.query(self.client.post("/textures/upload/finish")))
        self.assertEqual(self.bridge.sent("add_file"), [])

    def test_cancel(self):
        self.query(self.client.post("/textures/cancel"))
        self.assertEqual(self.bridge.sent("cancel"), [{"op": "cancel"}])

    def test_refusal_is_shown_as_error(self):
        self.bridge.answers["enable"] = {"ok": False, "error": {"code": "does_not_fit", "detail": "ui-2x"}}
        response = self.client.post("/textures/switch", data={"id": "ui-2x", "on": "1"})
        self.assertEqual(self.query(response).get("error"), bunker_text.t("pods.textures.error.does_not_fit"))
        self.bridge.answers["add_link"] = {"ok": False, "error": {"code": "busy", "detail": ""}}
        response = self.client.post("/textures/add-link", data={"url": "https://example.org/pack.zip"})
        self.assertEqual(self.query(response).get("error"), bunker_text.t("pods.textures.error.busy"))

    def test_an_unknown_refusal_keeps_its_detail(self):
        self.bridge.answers["remove"] = {"ok": False, "error": {"code": "new_code", "detail": "the disk said no"}}
        error = self.query(self.client.post("/textures/remove", data={"id": "ui-2x"}))["error"]
        self.assertIn("the disk said no", error)
        self.assertNotIn("new_code", error)

    def test_warning_only_with_small_memory_and_a_2x_pack_on(self):
        warning = bunker_text.t("pods.textures.memory_warning")

        def shown(memory, scale, on=True, served=False):
            self.app.state.served = served
            self.bridge.memory = memory
            self.bridge.packs = [pack(on=on, scale=scale)]
            android_textures.invalidate_pack_cache()
            return warning in self.client.get("/textures").text

        self.assertTrue(shown(3 * GIB, 2))
        self.assertTrue(shown(4 * GIB, 2))
        self.assertFalse(shown(8 * GIB, 2))
        self.assertFalse(shown(3 * GIB, 1))
        self.assertFalse(shown(3 * GIB, 2, on=False))
        self.assertFalse(shown(0, 2))  # unknown
        self.assertFalse(shown(3 * GIB, 2, served=True))  # the host's memory says nothing about the devices'

    def test_the_caution_is_always_shown(self):
        self.assertIn(bunker_text.t("pods.textures.memory_caution"), self.client.get("/textures").text)

    def test_pack_list_cache_hits_invalidates_on_files_upload_and_mutations(self):
        import json
        saved_assets = config.ASSETS_DIR
        self.addCleanup(lambda: setattr(config, "ASSETS_DIR", saved_assets))
        assets = config.DATA_DIR.parent / "server" / "assets"
        config.ASSETS_DIR = assets
        assets.mkdir(parents=True)
        calls = []

        def bridge(request):
            calls.append(request)
            if request["op"] == "list":
                return {"ok": True, "packs": [pack()], "memory": 8 * GIB,
                        "import": {"running": False, "finished": False, "error": None}, "staged": None}
            return {"ok": True}

        android_runtime.PACKS = bridge
        android_textures.invalidate_pack_cache()
        first = self.client.get("/textures")
        second = self.client.get("/textures")
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.text, second.text)
        list_calls = lambda: [request for request in calls if request["op"] == "list"]
        self.assertEqual(len(list_calls()), 1)
        root = assets.parent / "texture-packs"
        root.mkdir()
        (root / "enabled.json").write_text(json.dumps({"format": 2, "enabled": []}))
        self.client.get("/textures")
        self.assertEqual(len(list_calls()), 2)
        upload = config.DATA_DIR / android_textures.UPLOAD_NAME
        upload.write_bytes(b"piece")
        self.client.get("/textures")
        self.assertEqual(len(list_calls()), 3)
        self.assertEqual(self.client.post("/textures/upload", params={"offset": 0}, content=b"piece").status_code, 200)
        self.client.get("/textures")
        self.assertEqual(len(list_calls()), 4)
        self.assertEqual(self.client.post("/textures/switch", data={"id": "ui-2x", "on": "1"}).status_code, 303)
        self.client.get("/textures")
        self.assertEqual(len(list_calls()), 5)
        # Shallow pack metadata (pack.json/bundles), list.bin candidates and PACKS identity invalidate too.
        pack_dir = root / "ui-2x.android"
        (pack_dir / "bundles").mkdir(parents=True)
        (pack_dir / "pack.json").write_text(json.dumps({"id": "ui-2x"}))
        self.client.get("/textures")
        self.assertEqual(len(list_calls()), 6)
        (pack_dir / "pack.json").write_text(json.dumps({"id": "ui-2x", "version": "2"}))
        self.client.get("/textures")
        self.assertEqual(len(list_calls()), 7)
        (pack_dir / "bundles" / "bundle.assetbundle").write_bytes(b"bundle")
        self.client.get("/textures")
        self.assertEqual(len(list_calls()), 8)
        list_path = assets / "revisions" / "0" / "android" / "list.bin"
        list_path.parent.mkdir(parents=True)
        list_path.write_bytes(b"list")
        self.client.get("/textures")
        self.assertEqual(len(list_calls()), 9)
        android_runtime.PACKS = lambda request: (calls.append(request) or (
            {"ok": True, "packs": [pack()], "memory": 8 * GIB,
             "import": {"running": False, "finished": False, "error": None}, "staged": None}
            if request["op"] == "list" else {"ok": True}))
        self.client.get("/textures")
        self.assertEqual(len(list_calls()), 10)
        self.client.get("/textures")
        self.assertEqual(len(list_calls()), 10)
        # Active/staged imports bypass the cache so progress and state stay live.
        for label, answer in (
            ("active", {"ok": True, "packs": [], "memory": 0, "import": {"running": True}, "staged": None}),
            ("staged", {"ok": True, "packs": [], "memory": 0, "import": {"running": False}, "staged": {"id": "x", "size": 1}}),
        ):
            with self.subTest(import_state=label):
                calls.clear()
                android_runtime.PACKS = lambda request, answer=answer: (calls.append(request) or (
                    answer if request["op"] == "list" else {"ok": True}))
                android_textures.invalidate_pack_cache()
                self.client.get("/textures")
                self.client.get("/textures")
                self.assertEqual(len(list_calls()), 2)

    def test_pack_key_is_shallow_and_safe_on_symlink_loops(self):
        import json
        from unittest import mock
        import pod_file_cache
        saved_assets = config.ASSETS_DIR
        self.addCleanup(lambda: setattr(config, "ASSETS_DIR", saved_assets))
        assets = config.DATA_DIR.parent / "server" / "assets"
        config.ASSETS_DIR = assets
        root = assets.parent / "texture-packs"
        pack_dir = root / "ui-2x.android"
        deep = pack_dir / "bundles" / "sub"
        deep.mkdir(parents=True)
        (pack_dir / "pack.json").write_text(json.dumps({"id": "ui-2x"}))
        for i in range(200):
            (deep / f"deep-{i}.assetbundle").write_bytes(b"x")
        (root / "loop").symlink_to(root)
        (root / "loopself").symlink_to(root / "loopself")
        self.bridge.packs = [pack()]
        calls = []
        original = pod_file_cache.file_key

        def counted(path):
            calls.append(path)
            return original(path)

        with mock.patch.object(pod_file_cache, "file_key", side_effect=counted), \
                mock.patch.object(Path, "rglob", side_effect=AssertionError("textures key must not walk the tree")):
            first = android_textures._pack_list_key(self.bridge)
            per_key = len(calls)
            self.assertLessEqual(per_key, 30)
            calls.clear()
            self.client.get("/textures")
            self.client.get("/textures")
            self.assertEqual(len(self.bridge.sent("list")), 1)
            self.assertEqual(calls[:per_key], calls[per_key:2 * per_key])
            # Files deeper than the pack/bundles directories are not material to the key.
            for i in range(100):
                (deep / f"more-{i}.assetbundle").write_bytes(b"y")
            self.assertEqual(android_textures._pack_list_key(self.bridge), first)
            # Direct bundle-folder additions do change the shallow directory snapshot.
            (pack_dir / "bundles" / "direct.assetbundle").write_bytes(b"z")
            self.assertNotEqual(android_textures._pack_list_key(self.bridge), first)
        self.assertEqual(len(self.bridge.sent("list")), 1)

    def test_progress_gives_words(self):
        self.bridge.adding = dict(self.bridge.adding, running=False, id="ui-2x", name="UI art 2×", done=10, total=40,
                                  error={"code": "no_space", "detail": "1500000000"})
        progress = self.client.get("/textures/progress").json()
        self.assertEqual((progress["running"], progress["done"], progress["total"], progress["name"]), (False, 10, 40, "UI art 2×"))
        self.assertIn("1.5 GB", progress["error_text"])
        self.assertNotIn("no_space", progress["error_text"])

    def test_progress_while_adding(self):
        self.bridge.adding = dict(self.bridge.adding, running=True, id="ui-2x", name="UI art 2×", done=5, total=10)
        progress = self.client.get("/textures/progress").json()
        self.assertEqual((progress["running"], progress["error_text"]), (True, ""))
        page = self.client.get("/textures").text
        self.assertIn('role="progressbar"', page)
        self.assertIn('action="/textures/cancel"', page)

    def test_the_added_banner_is_for_a_pack_that_is_here_and_off(self):
        # How the last import ended stays in the server until the next one: the banner follows the pack, not that.
        added = bunker_text.t("pods.textures.added", name="UI art 2×")
        self.bridge.adding = dict(self.bridge.adding, finished=True, id="ui-2x", name="UI art 2×")
        self.bridge.packs = [pack(on=False)]
        android_textures.invalidate_pack_cache()
        self.assertIn(added, self.client.get("/textures").text)
        self.bridge.packs = [pack(on=True)]
        android_textures.invalidate_pack_cache()
        self.assertNotIn(added, self.client.get("/textures").text)
        self.bridge.packs = []  # removed since
        android_textures.invalidate_pack_cache()
        self.assertNotIn(added, self.client.get("/textures").text)

    def test_an_unfinished_pack_is_shown_and_can_be_discarded(self):
        self.bridge.staged = {"id": "ui-2x", "size": 5_000_000}
        page = self.client.get("/textures").text
        self.assertIn(bunker_text.t("pods.textures.unfinished", id="ui-2x", size="5 MB"), page)
        self.assertIn('action="/textures/discard"', page)
        self.query(self.client.post("/textures/discard"))
        self.assertEqual(self.bridge.sent("discard"), [{"op": "discard"}])
        self.bridge.staged = None
        self.assertNotIn('action="/textures/discard"', self.client.get("/textures").text)

    def test_an_upload_larger_than_the_free_space_is_refused_at_its_first_piece(self):
        self.patch(android_textures, "free_space", lambda path: 1_000_000)
        refused = self.client.post("/textures/upload", params={"offset": 0, "total": 3_000_000_000}, content=b"first piece")
        self.assertEqual(refused.status_code, 507)
        self.assertIn("GB", refused.json()["error_text"])
        self.assertFalse((config.DATA_DIR / "texture-pack-upload.zip").exists())
        self.patch(android_textures, "free_space", lambda path: 10_000_000_000)
        self.assertEqual(self.client.post("/textures/upload", params={"offset": 0, "total": 3_000_000_000}, content=b"first piece").json(), {"size": 11})

    def test_a_piece_that_cannot_be_written_takes_the_upload_with_it(self):
        self.client.post("/textures/upload", params={"offset": 0}, content=b"first ")

        def full(path, offset, body):
            raise OSError(28, "No space left on device")
        self.patch(android_textures, "write_piece", full)
        failed = self.client.post("/textures/upload", params={"offset": 6}, content=b"second")
        self.assertEqual(failed.status_code, 507)
        self.assertTrue(failed.json()["error_text"])
        self.assertFalse((config.DATA_DIR / "texture-pack-upload.zip").exists())

    def test_an_upload_can_be_discarded(self):
        self.client.post("/textures/upload", params={"offset": 0}, content=b"first ")
        self.assertEqual(self.client.post("/textures/upload/discard").status_code, 200)
        self.assertFalse((config.DATA_DIR / "texture-pack-upload.zip").exists())
        self.assertEqual(self.client.post("/textures/upload/discard").status_code, 200)  # nothing there: still fine

    def test_an_upload_the_server_refuses_is_not_kept(self):
        self.client.post("/textures/upload", params={"offset": 0}, content=b"zip bytes")
        self.bridge.answers["add_file"] = {"ok": False, "error": {"code": "busy", "detail": ""}}
        self.assertIn("error", self.query(self.client.post("/textures/upload/finish")))
        self.assertFalse((config.DATA_DIR / "texture-pack-upload.zip").exists())

    def test_an_abandoned_upload_goes_when_the_page_is_opened(self):
        now = [1000.0]
        self.patch(android_textures, "clock", lambda: now[0])
        self.client.post("/textures/upload", params={"offset": 0}, content=b"half a zip")
        now[0] += android_textures.UPLOAD_IDLE + 1  # no piece since: the page that sent it is gone
        self.client.get("/textures")
        self.assertFalse((config.DATA_DIR / "texture-pack-upload.zip").exists())

    def test_an_upload_still_being_sent_is_left_alone_when_the_page_is_opened_elsewhere(self):
        # The in-game Bunker beside Pod Programs, or a second tab: its view of the page is not the one sending.
        now = [1000.0]
        self.patch(android_textures, "clock", lambda: now[0])
        self.client.post("/textures/upload", params={"offset": 0}, content=b"first ")
        now[0] += 5
        self.client.get("/textures")
        self.assertEqual(self.client.post("/textures/upload", params={"offset": 6}, content=b"second").json(), {"size": 12})
        self.assertEqual((config.DATA_DIR / "texture-pack-upload.zip").read_bytes(), b"first second")

    def test_the_upload_of_a_running_import_is_left_alone(self):
        self.client.post("/textures/upload", params={"offset": 0}, content=b"being read")
        self.bridge.adding = dict(self.bridge.adding, running=True, id="ui-2x", name="UI art 2×")
        self.client.get("/textures")
        self.assertTrue((config.DATA_DIR / "texture-pack-upload.zip").exists())

    def patch(self, module, name, value):
        before = getattr(module, name)
        self.addCleanup(lambda: setattr(module, name, before))
        setattr(module, name, value)

    def test_a_bridge_that_fails_is_an_error_not_a_crash(self):
        def broken(request):
            raise OSError("no bridge")
        android_runtime.PACKS = broken
        self.assertEqual(self.client.get("/textures").status_code, 200)
        self.assertIn("error", self.query(self.client.post("/textures/switch", data={"id": "ui-2x", "on": "1"})))


class ProgramsPageTest(unittest.TestCase):
    def test_textures_is_offered(self):
        templates = root / "overlays/python/web/templates"
        self.assertIn('program("/textures"', (templates / "index.html").read_text(encoding="utf-8"))
        self.assertIn('href="/textures"', (templates / "base.html").read_text(encoding="utf-8"))

    @unittest.skipIf(android_textures is None, "needs fastapi and the prepared sources")
    def test_the_app_serves_the_page(self):
        import android_runtime
        fields = ("GAME_DB_PATH", "DATA_DIR", "BACKUP_DIR", "MASTERDATA_DIR", "NAMES_DIR", "ASSETS_DIR",
                  "RELEASE_DIR", "REVISIONS_DIR", "OTHER_LUNAR_TEAR_DIRS", "SHIM_LUNAR_TEAR_REF", "find_master_data_bin")
        saved = {name: getattr(config, name) for name in fields}
        self.addCleanup(lambda: [setattr(config, name, value) for name, value in saved.items()])
        before_packs = android_runtime.PACKS
        self.addCleanup(lambda: setattr(android_runtime, "PACKS", before_packs))
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            android_runtime.configure(work / "saves", work / "server", work / "tools", lambda *a: "{}", print)
            app = android_runtime.create_app("token", "http://testserver")
            routes = {getattr(route, "path", None) for route in app.routes}
            self.assertIn("/textures", routes)
            self.assertIn("/textures/switch", routes)
            client = TestClient(app, base_url="http://testserver", follow_redirects=False)
            client.cookies.set("lunar_tools", "token")
            response = client.get("/textures")
        self.assertEqual(response.status_code, 200)
        self.assertIn(bunker_text.t("pods.textures.title"), response.text)


if __name__ == "__main__":
    unittest.main()
