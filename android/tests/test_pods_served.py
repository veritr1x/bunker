"""Pod Programs on a computer for the devices that play on it (desktop_runtime.py --listen).

The pages answer by any name without the cookie, a change must still come from the pages themselves, the Archive's
links lead to its port and the second screen's pages are there.

Needs fastapi and httpx (the uv environment) and the prepared Tools sources (scripts/prepare.py).
"""

import http.server
import json
import socket
import tempfile
import threading
from pathlib import Path

import android_archive
import android_calendar
import android_display
import android_platforms
import android_players
import android_runtime
import bunker_text
import desktop_runtime
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from http_testlib import configured_runtime

ROOT = Path(__file__).resolve().parents[2]


class TestServed:
    @pytest.fixture(autouse=True)
    def _served_fixture(self):
        self.dir = tempfile.TemporaryDirectory()
        self.dispose_platform = None
        try:
            work = Path(self.dir.name)
            with configured_runtime(work / "saves", work / "server", work / "tools", lambda *a: "{}", print):
                yield
        finally:
            if self.dispose_platform is not None:
                self.dispose_platform()
                self.dispose_platform = None
            self.dir.cleanup()

    @pytest.fixture
    def client_factory(self, _served_fixture):
        def client(served, base="http://192.168.1.5:8090", names=()):
            app = android_runtime.create_app("token", "http://127.0.0.1:8888", served=served, names=names)
            return app, TestClient(app, base_url=base)

        return client

    def test_without_listen_the_app_is_made_as_before(self):
        # reincomp's players replace create_app with one that takes (token, origin) only.
        source = (ROOT / "overlays/python/desktop_runtime.py").read_text()
        assert "create_app(token, url, served=True, names=names) if listen else android_runtime.create_app(token, url)" in source

    def test_the_computers_addresses_and_names_reach_the_pages_without_the_cookie(self, client_factory):
        _, phone = client_factory(False)
        assert phone.get("/bunker/state").status_code == 403  # on a phone, as before
        own = socket.gethostname().split(".")[0]
        for base in (
            "http://192.168.1.5:8090",
            "http://127.0.0.1:8090",
            "http://localhost:8090",
            f"http://{own}:8090",
            f"http://{own.upper()}.local:8090",
        ):
            assert client_factory(True, base)[1].get("/bunker/state").status_code == 200, base

    def test_a_name_that_is_not_the_computers_is_refused(self, client_factory):
        # A page elsewhere that points its own name at this computer (DNS rebinding) sends that name as Host.
        assert client_factory(True, "http://evil.example:8090")[1].get("/bunker/state").status_code == 403
        assert client_factory(True, "http://studio.tail1234.ts.net:8090")[1].get("/bunker/state").status_code == 403
        named = client_factory(True, "http://Studio.tail1234.ts.net:8090", names=["studio.tail1234.ts.net"])[1]
        assert named.get("/bunker/state").status_code == 200  # --name
        assert android_archive.known_host("[fd7a::1]:8090")
        assert not (android_archive.known_host("192.168.1.5.evil.example:8090"))
        assert not (android_archive.known_host(""))

    def test_a_change_must_come_from_the_pages_themselves(self, client_factory):
        _, c = client_factory(True)
        assert c.post("/backups/create", headers={"Origin": "http://evil.example"}).status_code == 403
        assert c.post("/backups/create", headers={"Origin": "http://127.0.0.1:8090"}).status_code == 403
        assert c.post("/nothing", headers={"Origin": "http://192.168.1.5:8090"}).status_code != 403

    @pytest.mark.parametrize(
        "name",
        ["weapons", "costumes", "items", "upgrades", "memoirs"],
        ids=["weapons", "costumes", "items", "upgrades", "memoirs"],
    )
    def test_editor_shortcuts_open_the_device_player_in_the_requested_editor(self, client_factory, monkeypatch, name):
        _, client = client_factory(True)
        calls = []

        def device_player():
            calls.append("device_player")
            return 42

        with monkeypatch.context() as patch:
            patch.setattr(android_players, "device_player", device_player)
            dest = "edit/" + name if name in ("weapons", "costumes", "items") else name
            r = client.get("/" + name, follow_redirects=False)
            assert r.status_code == 303
            assert r.headers["location"] == "/users/42/" + dest
            calls.clear()
            client.get("/users/7/" + dest, follow_redirects=False)
            assert calls == []

    def test_the_archive_and_the_second_screen_are_served_beside(self, client_factory, monkeypatch):
        app, c = client_factory(True)
        archive = FastAPI()
        archive_call = {}
        bind_calls = []

        class Sock:
            def getsockname(self):
                return ("127.0.0.1", 8091)

            def close(self):
                pass

        def create_archive(assets, root, token, origin, archive_converters, *, served=False, names=(), original_master_provider=None):
            archive_call.update(served=served, names=names, original_master_provider=original_master_provider)
            return archive

        def bind(host, port):
            bind_calls.append((host, port))
            return Sock()

        with monkeypatch.context() as patch:
            patch.setattr(android_archive, "create_app", create_archive)
            patch.setattr(android_archive, "original_master", android_archive.original_master)
            patch.setattr(desktop_runtime, "_serve", lambda *args, **kwargs: None)
            patch.setattr(desktop_runtime, "_bind", bind)
            self.dispose_platform = desktop_runtime.serve_others(
                app, self.dir.name + "/saves", self.dir.name + "/server", self.dir.name + "/tools", "127.0.0.1", 8090
            )
        assert bind_calls == [("127.0.0.1", 8091)]
        assert (archive_call["served"], archive_call["names"]) == (True, ())
        assert callable(archive_call["original_master_provider"])
        r = c.get("/bunker/archive/records?tab=weapons&q=Fang", follow_redirects=False)
        assert r.status_code == 303
        assert r.headers["location"] == "http://192.168.1.5:8091/records?tab=weapons&q=Fang"
        a = TestClient(archive)
        for address in ("192.168.1.5", "[fd7a::1]", "studio.local"):
            r = a.get(archive.state.programs_url, headers={"host": f"{address}:8091"}, follow_redirects=False)
            assert r.status_code == 303
            assert r.headers["location"] == f"http://{address}:8090/"
        paths = {route.path for route in app.routes}
        assert {"/second/map", "/second/battle", "/second/bunker"} <= paths


class TestPlatformSettings:
    """Display and Controller kept on the computer for each platform, which each device fetches before Play."""

    @pytest.fixture(autouse=True)
    def _platform_settings_fixture(self):
        self.calendar, self.settings = android_calendar, android_platforms
        self.dir = tempfile.TemporaryDirectory()
        self.dispose_platform = None
        try:
            work = Path(self.dir.name)
            with configured_runtime(work / "saves", work / "server", work / "tools", lambda *a: "{}", print):
                self.app = android_runtime.create_app("token", "http://127.0.0.1:8888", served=True)
                self.dispose_platform = android_platforms.install(self.app)
                self.c = TestClient(self.app, base_url="http://192.168.1.5:8090", headers={"Origin": "http://192.168.1.5:8090"})
                yield
        finally:
            if self.dispose_platform is not None:
                self.dispose_platform()
                self.dispose_platform = None
            self.dir.cleanup()

    def test_each_platform_keeps_its_own_display_and_controller(self):
        iphone = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)"}
        page = self.c.get("/display", headers=iphone).text
        assert 'name="platform" value="ios"' in page
        assert 'value="fsr"' not in page  # iOS has no FSR; MetalFX instead
        assert 'name="platform" value="android"' in self.c.get("/display").text
        r = self.c.post(
            "/display", data={"platform": "ios", "fps": "60", "resolution": "native", "upscale": "metalfx"}, follow_redirects=False
        )
        assert r.status_code == 303, r.text
        assert "message=" in r.headers["location"]
        ios = (self.settings.folder("ios") / "display.conf").read_text()
        assert "fps=60\n" in ios
        assert "upscale=metalfx\n" in ios
        assert not (self.settings.folder("android").exists())
        # An Android-only choice is refused for iOS, and nothing is written.
        r = self.c.post("/display", data={"platform": "ios", "fps": "30", "resolution": "native", "upscale": "fsr"}, follow_redirects=False)
        assert "error=" in r.headers["location"]
        assert (self.settings.folder("ios") / "display.conf").read_text() == ios
        r = self.c.post("/controller", data={"platform": "android", "pad": "playstation", "cursor_speed": "fast"}, follow_redirects=False)
        assert r.status_code == 303, r.text
        assert "cursor_speed=fast" in (self.settings.folder("android") / "controller.conf").read_text()
        assert "platform=android" in self.c.get("/controller?platform=android&pad=playstation").text

    def test_scene_profiles_are_per_platform(self):
        for platform in self.settings.PLATFORMS:
            page = self.c.get("/display?platform=" + platform).text
            assert 'for="hdr_color">100%</output>' in page
            assert 'id="improve-shadow"' in page
            fields = {
                "platform": platform,
                "fps": "60",
                "resolution": "native",
                "hdr": "on",
                "hdr_color": "100",
                "hdr_hue": "-47",
                "hdr_paper": "260",
                "shadow_map": "2048",
                "shadow_strength": "120",
                "shadow_detail": "25",
            }
            response = self.c.post("/display", data=fields, follow_redirects=False)
            assert "message=" in response.headers["location"]
            path = self.settings.folder(platform) / "display.conf"
            saved = path.read_text()
            for key in ("hdr", "hdr_color", "hdr_hue", "hdr_paper", "shadow_map", "shadow_strength", "shadow_detail"):
                assert f"{key}={fields[key]}\n" in saved
            response = self.c.post("/display", data={**fields, "hdr_color": "201"}, follow_redirects=False)
            assert "error=" in response.headers["location"]
            assert saved == path.read_text()

    def test_the_controller_page_is_in_the_menu_and_on_the_home_page(self):
        self.app.state.desktop_pods = True  # as desktop_runtime.start sets it, without --controller
        for path in ("/", "/display"):
            assert 'href="/controller"' in self.c.get(path).text, path

    @pytest.mark.parametrize("platform", ["android", "ios"])
    def test_unlimited_for_a_phone_on_the_server(self, platform):
        response = self.c.post(
            "/display", data={"platform": platform, "fps": "1000", "resolution": "native"}, follow_redirects=False
        )
        assert response.status_code == 303 and "error=" not in response.headers["location"]
        assert self.settings.read_display(platform)["fps"] == "1000"
        page = self.c.get("/display", params={"platform": platform}).text
        assert '<option value="1000" selected>Unlimited</option>' in page

    def test_all_platforms_keep_frame_rate_by_default_and_respect_saved_choices(self):
        for platform in self.settings.PLATFORMS:
            defaults = self.settings.read_display(platform)
            assert (defaults["idle"], defaults["heat"]) == ("off", "off")
            self.settings.write_display(platform, {"fps": "120"})
            saved = (self.settings.folder(platform) / "display.conf").read_text()
            assert "idle=off\nheat=off\n" in saved
            if platform == "linux":
                continue
            choices = {"idle": "on"}
            if platform in ("android", "ios"):
                choices["heat"] = "on"
            self.settings.write_display(platform, choices)
            self.settings.write_display(platform, {"fps": "60"})
            current = self.settings.read_display(platform)
            assert (current["idle"], current["heat"]) == ("on", choices.get("heat", "off"))

    def test_windows_and_linux_are_reincomps_players(self):
        # What its launcher reads from display.conf (desktopDisplay in its launcher/display.go), and the file's lines.
        values = lambda platform: {key: [v for v, _ in choices] for key, choices in self.settings.options(platform).items()}
        windows, linux = values("windows"), values("linux")
        assert windows["fps"] == linux["fps"] == ["30", "60", "90", "120", "144", "165", "max", "1000"]
        assert values("android")["fps"] == values("ios")["fps"] == ["30", "60", "90", "120", "max", "1000"]
        assert windows["resolution"] == linux["resolution"] == ["540", "640", "720", "900", "1080", "1440", "2160", "native"]
        assert windows["upscale"] == ["off", "fsr31", "fsr4", "dlss"]
        assert (windows["screen"], windows["heat"], windows["window"]) == (["full"], ["off"], ["stretch"])
        assert linux["upscale"] == ["off", "fsr31", "dlss"]
        assert (linux["idle"], linux["shadows"], linux["bloom"]) == (["off"], ["on", "off"], ["on"])
        english = bunker_text.english()
        for platform in self.settings.PLATFORMS:
            table = values(platform)
            for key, value in self.settings.defaults(platform).items():
                assert value in table[key], (platform, key)
            for choices in self.settings.options(platform).values():
                assert all(words in english for _, words in choices if words), platform
        r = self.c.post(
            "/display",
            data={
                "platform": "windows",
                "fps": "165",
                "resolution": "1440",
                "upscale": "dlss",
                "fsr_quality": "3",
                "window_mode": "borderless",
            },
            follow_redirects=False,
        )
        assert "message=" in r.headers["location"]
        assert (
            (self.settings.folder("windows") / "display.conf").read_text()
            == "fps=165\nresolution=1440\nscreen=full\ntextures=full\nidle=off\nheat=off\nshadows=on\nreflections=on\n"
            "bloom=on\nupscale=dlss\nwindow=stretch\nfsr_quality=3\nfsr_sharpness=20\nwindow_mode=borderless\n"
        )
        # The separate keyboard guide can include the word "Key" anywhere.
        # Only desktop players get a keyboard column in the controller table.
        key = bunker_text.t("pods.controller.column.key")
        for design in ("new", "classic"):
            self.c.cookies.set("lunar_design", design)
            for platform in ("windows", "linux", "android", "ios"):
                html = self.c.get("/controller?platform=" + platform).text
                desktop = platform in ("windows", "linux")
                assert (f"<th>{key}</th>" in html) == desktop
                assert (f'data-label="{key}"' in html) == desktop

    def test_a_page_has_every_setting_its_platform_can_change(self):
        for platform in self.settings.PLATFORMS:
            page = self.c.get("/display?platform=" + platform).text
            assert '<label for="fps">Frame rate<details class="info">' in page
            offered = self.settings.options(platform)
            for key in android_display.SETTINGS:
                assert (f'name="{key}"' in page) == (len(offered.get(key, ())) > 1), (platform, key)

    def test_reincomps_switches_are_saved_only_when_changed(self):
        # The keys and values reincomp's launcher reads (desktopDisplay in its launcher/display.go).
        changed = {"vsync": "on", "texture_compression": "off", "renderer": "software"}
        usual = {"vsync": "off", "texture_compression": "on", "renderer": "gpu"}
        for platform in ("windows", "linux"):
            path = self.settings.folder(platform) / "display.conf"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("fps=144\nresolution=default\n")  # its 1600 x 900 window, from before reincomp 1.11
            assert self.settings.read_display(platform)["resolution"] == "1080"
            form = {"platform": platform, "fps": "144", "resolution": "1080"}
            self.c.post("/display", data={**form, **changed}, follow_redirects=False)
            assert "vsync=on\ntexture_compression=off\nrenderer=software\n" in path.read_text()
            self.c.post("/display", data={**form, **usual}, follow_redirects=False)
            assert not any(key + "=" in path.read_text() for key in usual)

    def test_desktop_supersampling_is_optional_and_mobile_uses_resolution(self):
        base = {"fps": "60", "resolution": "1080"}
        for platform in ("windows", "linux"):
            path = self.settings.folder(platform) / "display.conf"
            page = self.c.get("/display?platform=" + platform).text
            assert 'name="supersample"' in page
            assert page.index('name="fps"') < page.index('name="supersample"')
            assert page.index('name="upscale"') < page.index('name="supersample"')
            assert "Not recommended" in page
            fields = {**base, "platform": platform}
            for scale in ("150", "200"):
                self.c.post("/display", data={**fields, "supersample": scale}, follow_redirects=False)
                assert f"supersample={scale}\n" in path.read_text()
                assert self.settings.read_display(platform)["supersample"] == scale
            self.c.post("/display", data=fields, follow_redirects=False)
            before = path.read_bytes()
            assert b"supersample=200" in before
            reply = self.c.post("/display", data={**fields, "supersample": "300"}, follow_redirects=False)
            assert "error=" in reply.headers["location"]
            assert path.read_bytes() == before
            self.c.post("/display", data={**fields, "supersample": "off"}, follow_redirects=False)
            assert "supersample=" not in path.read_text()
        for platform in ("android", "ios"):
            page = self.c.get("/display?platform=" + platform).text
            assert 'id="supersample"' in page
            assert 'name="supersample"' not in page
            fields = {**base, "platform": platform}
            reply = self.c.post("/display", data={**fields, "supersample": "150"}, follow_redirects=False)
            assert "error=" in reply.headers["location"]
            self.c.post("/display", data={**fields, "resolution": "native150"}, follow_redirects=False)
            assert self.settings.read_display(platform)["resolution"] == "native150"

    def test_the_browser_says_which_platform(self):
        for agent, platform in (
            ("Mozilla/5.0 (Linux; Android 14; Pixel 8; wv) AppleWebKit/537.36 Chrome/126.0 Mobile Safari/537.36", "android"),
            ("Mozilla/5.0 (iPad; CPU OS 17_5 like Mac OS X) AppleWebKit/605.1.15", "ios"),
            ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Version/17.5 Safari/605.1.15", "ios"),
            # WebView2, reincomp's Windows window
            ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36 Edg/126.0", "windows"),
            # WebKitGTK, reincomp's Linux window: Safari's words, but X11
            ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15", "linux"),
            ("Mozilla/5.0 (X11; Ubuntu; Linux x86_64; rv:127.0) Gecko/20100101 Firefox/127.0", "linux"),
            ("", "android"),
            ("curl/8.5", "android"),
        ):
            assert self.settings.from_agent(agent) == platform, agent

    def test_each_clearing_of_the_day_markers_is_counted_for_the_devices(self):
        self.calendar.client_days_file().parent.mkdir(parents=True)
        self.calendar.mark_client_days_reset()
        self.calendar.clock_moved(2, 1)
        assert self.settings.generation_path().read_text() == "2\n"
        assert self.calendar.client_days_file().exists()  # the computer's own player, as before


class TestPacksBridge:
    """Pod Programs' texture-pack requests go to the server's control endpoint (bunker-server's POST /packs)."""

    @pytest.fixture(autouse=True)
    def _packs_bridge_fixture(self):
        self.runtime = desktop_runtime
        self.before = (desktop_runtime._control, desktop_runtime._token)
        try:
            yield
        finally:
            self.runtime._control, self.runtime._token = self.before

    def test_packs_hook_posts_to_the_control_endpoint(self):
        seen = {}

        class Control(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                seen.update(
                    path=self.path,
                    token=self.headers.get("X-Bunker-Token"),
                    body=json.loads(self.rfile.read(int(self.headers["Content-Length"]))),
                )
                answer = json.dumps({"ok": True, "packs": [], "memory": 0, "import": {"running": False}}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(answer)))
                self.end_headers()
                self.wfile.write(answer)

            def log_message(self, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Control)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            self.runtime._control, self.runtime._token = f"http://127.0.0.1:{server.server_port}", "the-token"
            answer = self.runtime._packs({"op": "list"})
            assert answer == {"ok": True, "packs": [], "memory": 0, "import": {"running": False}}
            assert seen == {"path": "/packs", "token": "the-token", "body": {"op": "list"}}
        finally:
            server.shutdown()
            server.server_close()

    def test_packs_hook_reports_a_server_that_does_not_answer(self):
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()  # nothing listens there now
        self.runtime._control, self.runtime._token = f"http://127.0.0.1:{port}", "the-token"
        answer = self.runtime._packs({"op": "list"})
        assert answer["ok"] is False
        assert answer["error"]["code"] == "server"
        assert answer["error"]["detail"]

    def test_pages_have_no_packs_bridge_until_a_runtime_sets_one(self):
        assert hasattr(android_runtime, "PACKS")


class TestArguments:
    def test_pod_programs_and_the_archive_follow_the_servers_port_offset(self):
        base = ["--data", "d", "--assets", "a", "--tools", "t", "--control", "c"]
        args = desktop_runtime.arguments([*base, "--listen", "0.0.0.0", "--port-offset", "7"])[1]  # noqa: S104 - checks the all-interfaces address
        assert (args.listen, args.port_offset) == ("0.0.0.0", 7)  # noqa: S104 - checks the all-interfaces address
        assert desktop_runtime.arguments(base)[1].listen == ""
