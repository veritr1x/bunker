#!/usr/bin/env python3
"""Pod Programs on a computer for the devices that play on it (desktop_runtime.py --listen): the pages answer by
any name without the cookie, a change must still come from the pages themselves, the Archive's links lead to its
port and the second screen's pages are there.

Needs fastapi and httpx (the Android Python requirements) and the prepared Tools sources (scripts/prepare.py).
"""
from pathlib import Path
import sys, tempfile, unittest
from unittest.mock import patch

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "android/app/src/main/python"))


class Served(unittest.TestCase):
    def setUp(self):
        import android_runtime
        self.runtime = android_runtime
        self.dir = tempfile.TemporaryDirectory()
        self.dispose_platform = None
        work = Path(self.dir.name)
        android_runtime.configure(work / "saves", work / "server", work / "tools", lambda *a: "{}", print)

    def tearDown(self):
        if self.dispose_platform is not None:
            self.dispose_platform()
            self.dispose_platform = None
        self.dir.cleanup()

    def client(self, served, base="http://192.168.1.5:8090", names=()):
        from fastapi.testclient import TestClient
        app = self.runtime.create_app("token", "http://127.0.0.1:8888", served=served, names=names)
        return app, TestClient(app, base_url=base)

    def test_without_listen_the_app_is_made_as_before(self):
        # reincomp's players replace create_app with one that takes (token, origin) only.
        source = (root / "overlays/python/desktop_runtime.py").read_text()
        self.assertIn("create_app(token, url, served=True, names=names) if listen else android_runtime.create_app(token, url)", source)

    def test_the_computers_addresses_and_names_reach_the_pages_without_the_cookie(self):
        import socket
        _, phone = self.client(False)
        self.assertEqual(phone.get("/bunker/state").status_code, 403)  # on a phone, as before
        own = socket.gethostname().split(".")[0]
        for base in ("http://192.168.1.5:8090", "http://127.0.0.1:8090", "http://localhost:8090",
                     f"http://{own}:8090", f"http://{own.upper()}.local:8090"):
            self.assertEqual(self.client(True, base)[1].get("/bunker/state").status_code, 200, base)

    def test_a_name_that_is_not_the_computers_is_refused(self):
        # A page elsewhere that points its own name at this computer (DNS rebinding) sends that name as Host.
        import android_archive
        self.assertEqual(self.client(True, "http://evil.example:8090")[1].get("/bunker/state").status_code, 403)
        self.assertEqual(self.client(True, "http://studio.tail1234.ts.net:8090")[1].get("/bunker/state").status_code, 403)
        named = self.client(True, "http://Studio.tail1234.ts.net:8090", names=["studio.tail1234.ts.net"])[1]
        self.assertEqual(named.get("/bunker/state").status_code, 200)  # --name
        self.assertTrue(android_archive.known_host("[fd7a::1]:8090"))
        self.assertFalse(android_archive.known_host("192.168.1.5.evil.example:8090"))
        self.assertFalse(android_archive.known_host(""))

    def test_a_change_must_come_from_the_pages_themselves(self):
        _, c = self.client(True)
        self.assertEqual(c.post("/backups/create", headers={"Origin": "http://evil.example"}).status_code, 403)
        self.assertEqual(c.post("/backups/create", headers={"Origin": "http://127.0.0.1:8090"}).status_code, 403)
        self.assertNotEqual(c.post("/nothing", headers={"Origin": "http://192.168.1.5:8090"}).status_code, 403)

    def test_editor_shortcuts_open_the_device_player_in_the_requested_editor(self):
        import android_players
        _, client = self.client(True)
        with patch.object(android_players, "device_player", return_value=42) as device:
            for name in ("weapons", "costumes", "items", "upgrades", "memoirs"):
                with self.subTest(name=name):
                    dest = "edit/" + name if name in ("weapons", "costumes", "items") else name
                    r = client.get("/" + name, follow_redirects=False)
                    self.assertEqual(r.status_code, 303)
                    self.assertEqual(r.headers["location"], "/users/42/" + dest)
                    device.reset_mock()
                    client.get("/users/7/" + dest, follow_redirects=False)
                    device.assert_not_called()

    def test_the_archive_and_the_second_screen_are_served_beside(self):
        import android_archive
        import desktop_runtime
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        app, c = self.client(True)
        archive = FastAPI()
        with patch.object(android_archive, "create_app", return_value=archive) as make, \
                patch.object(android_archive, "original_master", android_archive.original_master), \
                patch.object(desktop_runtime, "_serve"), patch.object(desktop_runtime, "_bind") as bind:
            bind.return_value.getsockname.return_value = ("127.0.0.1", 8091)
            self.dispose_platform = desktop_runtime.serve_others(
                app, self.dir.name + "/saves", self.dir.name + "/server", self.dir.name + "/tools", "127.0.0.1", 8090)
        bind.assert_called_once_with("127.0.0.1", 8091)
        self.assertEqual((make.call_args.kwargs["served"], make.call_args.kwargs["names"]), (True, ()))
        self.assertTrue(callable(make.call_args.kwargs["original_master_provider"]))
        r = c.get("/bunker/archive/records?tab=weapons&q=Fang", follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        self.assertEqual(r.headers["location"], "http://192.168.1.5:8091/records?tab=weapons&q=Fang")
        a = TestClient(archive)
        for address in ("192.168.1.5", "[fd7a::1]", "studio.local"):
            r = a.get(archive.state.programs_url, headers={"host": f"{address}:8091"}, follow_redirects=False)
            self.assertEqual(r.status_code, 303)
            self.assertEqual(r.headers["location"], f"http://{address}:8090/")
        paths = {route.path for route in app.routes}
        self.assertTrue({"/second/map", "/second/battle", "/second/bunker"} <= paths)


class PlatformSettings(unittest.TestCase):
    """Display and Controller kept on the computer for each platform, which each device fetches before Play."""

    def setUp(self):
        import android_calendar, android_runtime, android_platforms
        self.calendar, self.settings = android_calendar, android_platforms
        self.dir = tempfile.TemporaryDirectory()
        work = Path(self.dir.name)
        android_runtime.configure(work / "saves", work / "server", work / "tools", lambda *a: "{}", print)
        from fastapi.testclient import TestClient
        self.app = android_runtime.create_app("token", "http://127.0.0.1:8888", served=True)
        self.dispose_platform = android_platforms.install(self.app)
        self.c = TestClient(self.app, base_url="http://192.168.1.5:8090", headers={"Origin": "http://192.168.1.5:8090"})

    def tearDown(self):
        if self.dispose_platform is not None:
            self.dispose_platform()
            self.dispose_platform = None
        self.dir.cleanup()

    def test_each_platform_keeps_its_own_display_and_controller(self):
        iphone = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)"}
        page = self.c.get("/display", headers=iphone).text
        self.assertIn('name="platform" value="ios"', page)
        self.assertNotIn('value="fsr"', page)  # iOS has no FSR; MetalFX instead
        self.assertIn('name="platform" value="android"', self.c.get("/display").text)
        r = self.c.post("/display", data={"platform": "ios", "fps": "60", "resolution": "native", "upscale": "metalfx"},
                        follow_redirects=False)
        self.assertEqual(r.status_code, 303, r.text)
        self.assertIn("message=", r.headers["location"])
        ios = (self.settings.folder("ios") / "display.conf").read_text()
        self.assertIn("fps=60\n", ios)
        self.assertIn("upscale=metalfx\n", ios)
        self.assertFalse(self.settings.folder("android").exists())
        # An Android-only choice is refused for iOS, and nothing is written.
        r = self.c.post("/display", data={"platform": "ios", "fps": "30", "resolution": "native", "upscale": "fsr"},
                        follow_redirects=False)
        self.assertIn("error=", r.headers["location"])
        self.assertEqual((self.settings.folder("ios") / "display.conf").read_text(), ios)
        r = self.c.post("/controller", data={"platform": "android", "pad": "playstation", "cursor_speed": "fast"},
                        follow_redirects=False)
        self.assertEqual(r.status_code, 303, r.text)
        self.assertIn("cursor_speed=fast", (self.settings.folder("android") / "controller.conf").read_text())
        self.assertIn("platform=android", self.c.get("/controller?platform=android&pad=playstation").text)

    def test_scene_profiles_are_per_platform(self):
        for platform in self.settings.PLATFORMS:
            page = self.c.get("/display?platform=" + platform).text
            self.assertIn('for="hdr_color">100%</output>', page)
            self.assertIn('id="improve-shadow"', page)
            fields = {"platform": platform, "fps": "60", "resolution": "native",
                      "hdr": "on", "hdr_color": "100", "hdr_hue": "-47", "hdr_paper": "260",
                      "shadow_map": "2048", "shadow_strength": "120", "shadow_detail": "25"}
            response = self.c.post("/display", data=fields, follow_redirects=False)
            self.assertIn("message=", response.headers["location"])
            path = self.settings.folder(platform) / "display.conf"
            saved = path.read_text()
            for key in ("hdr", "hdr_color", "hdr_hue", "hdr_paper", "shadow_map", "shadow_strength", "shadow_detail"):
                self.assertIn(f"{key}={fields[key]}\n", saved)
            response = self.c.post("/display", data={**fields, "hdr_color": "201"}, follow_redirects=False)
            self.assertIn("error=", response.headers["location"])
            self.assertEqual(saved, path.read_text())

    def test_the_controller_page_is_in_the_menu_and_on_the_home_page(self):
        self.app.state.desktop_pods = True  # as desktop_runtime.start sets it, without --controller
        for path in ("/", "/display"):
            self.assertIn('href="/controller"', self.c.get(path).text, path)

    def test_all_platforms_keep_frame_rate_by_default_and_respect_saved_choices(self):
        for platform in self.settings.PLATFORMS:
            with self.subTest(platform=platform):
                defaults = self.settings.read_display(platform)
                self.assertEqual((defaults["idle"], defaults["heat"]), ("off", "off"))
                self.settings.write_display(platform, {"fps": "120"})
                saved = (self.settings.folder(platform) / "display.conf").read_text()
                self.assertIn("idle=off\nheat=off\n", saved)
                if platform == "linux":
                    continue
                choices = {"idle": "on"}
                if platform in ("android", "ios"):
                    choices["heat"] = "on"
                self.settings.write_display(platform, choices)
                self.settings.write_display(platform, {"fps": "60"})
                current = self.settings.read_display(platform)
                self.assertEqual((current["idle"], current["heat"]), ("on", choices.get("heat", "off")))

    def test_windows_and_linux_are_reincomps_players(self):
        # reincomp's desktop_display.install: its choices, and its file (Android's settings, then the upscaler's and the window's).
        values = lambda platform: {key: [v for v, _ in choices] for key, choices in self.settings.options(platform).items()}
        windows, linux = values("windows"), values("linux")
        self.assertEqual(windows["fps"], ["30", "60", "90", "120", "144", "165", "max"])
        self.assertEqual(windows["resolution"], ["default", "540", "640", "720", "900", "1080", "1440", "2160", "native"])
        self.assertEqual(windows["upscale"], ["off", "fsr31", "fsr4", "dlss"])
        self.assertEqual((windows["screen"], windows["heat"], windows["window"]), (["full"], ["off"], ["stretch"]))
        self.assertEqual(list(windows)[-3:], ["fsr_quality", "fsr_sharpness", "window_mode"])
        self.assertEqual((linux["upscale"], linux["idle"], linux["shadows"], linux["bloom"]), (["off"], ["off"], ["on", "off"], ["on"]))
        english = __import__("bunker_text").english()
        for platform in self.settings.PLATFORMS:
            table = values(platform)
            for key, value in self.settings.defaults(platform).items():
                self.assertIn(value, table[key], (platform, key))
            for choices in self.settings.options(platform).values():
                self.assertTrue(all(words in english for _, words in choices if words), platform)
        r = self.c.post("/display", data={"platform": "windows", "fps": "165", "resolution": "1440", "upscale": "dlss",
                                          "fsr_quality": "3", "window_mode": "borderless"}, follow_redirects=False)
        self.assertIn("message=", r.headers["location"])
        self.assertEqual((self.settings.folder("windows") / "display.conf").read_text(),
                         "fps=165\nresolution=1440\nscreen=full\ntextures=full\nidle=off\nheat=off\nshadows=on\nreflections=on\n"
                         "bloom=on\nupscale=dlss\nwindow=stretch\nfsr_quality=3\nfsr_sharpness=20\nwindow_mode=borderless\n")
        page = self.c.get("/display?platform=linux").text
        self.assertIn('name="window_mode"', page)
        self.assertNotIn('name="fsr_quality"', page)  # no upscaler on Linux yet
        self.assertIn('name="shadows"', page)
        self.assertNotIn('name="bloom"', page)
        # The separate keyboard guide can include the word "Key" anywhere.
        # Only desktop players get a keyboard column in the controller table.
        key = __import__("bunker_text").t("pods.controller.column.key")
        for design in ("new", "classic"):
            self.c.cookies.set("lunar_design", design)
            for platform in ("windows", "linux", "android", "ios"):
                with self.subTest(design=design, platform=platform):
                    html = self.c.get("/controller?platform=" + platform).text
                    desktop = platform in ("windows", "linux")
                    self.assertEqual(f"<th>{key}</th>" in html, desktop)
                    self.assertEqual(f'data-label="{key}"' in html, desktop)

    def test_desktop_supersampling_is_optional_and_mobile_uses_resolution(self):
        base = {"fps": "60", "resolution": "1080"}
        for platform in ("windows", "linux"):
            with self.subTest(platform=platform):
                path = self.settings.folder(platform) / "display.conf"
                page = self.c.get("/display?platform=" + platform).text
                self.assertIn('name="supersample"', page)
                self.assertLess(page.index('name="fps"'), page.index('name="supersample"'))
                if platform == "windows":
                    self.assertLess(page.index('name="upscale"'), page.index('name="supersample"'))
                self.assertIn("Not recommended", page)
                fields = {**base, "platform": platform}
                for scale in ("150", "200"):
                    self.c.post("/display", data={**fields, "supersample": scale}, follow_redirects=False)
                    self.assertIn(f"supersample={scale}\n", path.read_text())
                    self.assertEqual(self.settings.read_display(platform)["supersample"], scale)
                self.c.post("/display", data=fields, follow_redirects=False)
                before = path.read_bytes()
                self.assertIn(b"supersample=200", before)
                reply = self.c.post("/display", data={**fields, "supersample": "300"}, follow_redirects=False)
                self.assertIn("error=", reply.headers["location"])
                self.assertEqual(path.read_bytes(), before)
                self.c.post("/display", data={**fields, "supersample": "off"}, follow_redirects=False)
                self.assertNotIn("supersample=", path.read_text())
        for platform in ("android", "ios"):
            page = self.c.get("/display?platform=" + platform).text
            self.assertIn('id="supersample"', page)
            self.assertNotIn('name="supersample"', page)
            fields = {**base, "platform": platform}
            reply = self.c.post("/display", data={**fields, "supersample": "150"}, follow_redirects=False)
            self.assertIn("error=", reply.headers["location"])
            self.c.post("/display", data={**fields, "resolution": "native150"}, follow_redirects=False)
            self.assertEqual(self.settings.read_display(platform)["resolution"], "native150")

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
                ("", "android"), ("curl/8.5", "android")):
            self.assertEqual(self.settings.from_agent(agent), platform, agent)

    def test_each_clearing_of_the_day_markers_is_counted_for_the_devices(self):
        self.calendar.client_days_file().parent.mkdir(parents=True)
        self.calendar.mark_client_days_reset()
        self.calendar.clock_moved(2, 1)
        self.assertEqual(self.settings.generation_path().read_text(), "2\n")
        self.assertTrue(self.calendar.client_days_file().exists())  # the computer's own player, as before


class PacksBridge(unittest.TestCase):
    """Pod Programs' texture-pack requests go to the server's control endpoint (bunker-server's POST /packs)."""

    def setUp(self):
        import desktop_runtime
        self.runtime = desktop_runtime
        self.before = (desktop_runtime._control, desktop_runtime._token)

    def tearDown(self):
        self.runtime._control, self.runtime._token = self.before

    def test_packs_hook_posts_to_the_control_endpoint(self):
        import http.server, json, threading
        seen = {}

        class Control(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                seen.update(path=self.path, token=self.headers.get("X-Bunker-Token"),
                            body=json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                answer = json.dumps({"ok": True, "packs": [], "memory": 0, "import": {"running": False}}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(answer)))
                self.end_headers()
                self.wfile.write(answer)

            def log_message(self, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Control)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.runtime._control, self.runtime._token = f"http://127.0.0.1:{server.server_port}", "the-token"
        answer = self.runtime._packs({"op": "list"})
        self.assertEqual(answer, {"ok": True, "packs": [], "memory": 0, "import": {"running": False}})
        self.assertEqual(seen, {"path": "/packs", "token": "the-token", "body": {"op": "list"}})

    def test_packs_hook_reports_a_server_that_does_not_answer(self):
        import socket
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()  # nothing listens there now
        self.runtime._control, self.runtime._token = f"http://127.0.0.1:{port}", "the-token"
        answer = self.runtime._packs({"op": "list"})
        self.assertIs(answer["ok"], False)
        self.assertEqual(answer["error"]["code"], "server")
        self.assertTrue(answer["error"]["detail"])

    def test_pages_have_no_packs_bridge_until_a_runtime_sets_one(self):
        import android_runtime
        self.assertTrue(hasattr(android_runtime, "PACKS"))


class Arguments(unittest.TestCase):
    def test_pod_programs_and_the_archive_follow_the_servers_port_offset(self):
        import desktop_runtime
        base = ["--data", "d", "--assets", "a", "--tools", "t", "--control", "c"]
        args = desktop_runtime.arguments(base + ["--listen", "0.0.0.0", "--port-offset", "7"])[1]
        self.assertEqual((args.listen, args.port_offset), ("0.0.0.0", 7))
        self.assertEqual(desktop_runtime.arguments(base)[1].listen, "")


if __name__ == "__main__":
    unittest.main()
