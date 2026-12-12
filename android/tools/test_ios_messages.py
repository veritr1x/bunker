#!/usr/bin/env python3
"""On iPhone and iPad there is no Deploy after a change the game reads as it
launches: ios_runtime turns "Close Pod Programs and tap Deploy." into "Close
Pod Programs, then restart the game." on every page that says it, Mods and
Start a new day included. Needs fastapi."""
from pathlib import Path
from urllib.parse import parse_qs, urlparse
import ctypes, sys, unittest
from unittest import mock

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "android/app/src/main/python"))
sys.path.insert(0, str(root / "ios/python"))
import android_calendar  # noqa: E402
import android_display  # noqa: E402
import android_mods  # noqa: E402
import android_patcher  # noqa: E402
import android_runtime  # noqa: E402

IOS = "Close Pod Programs, then restart the game."


def message(response):
    return parse_qs(urlparse(response.headers["location"]).query).get("message", [""])[0]


class IosMessages(unittest.TestCase):
    def setUp(self):
        # ios_runtime looks up the launcher's functions in its own process as it loads.
        with mock.patch.object(ctypes, "CDLL", lambda name: mock.MagicMock()):
            import ios_runtime
        for module in (android_patcher, android_display, android_calendar, android_mods):
            p = mock.patch.object(module, "redirect", module.redirect)
            p.start()
            self.addCleanup(p.stop)
        for name in ("TEXTURES", "UPSCALE", "WINDOW"):
            p = mock.patch.object(android_display, name, getattr(android_display, name))
            p.start()
            self.addCleanup(p.stop)
        ios_runtime._adapt_patcher()

    def test_pod_log_includes_refusals_and_totals_only(self):
        from fastapi import FastAPI
        from fastapi.responses import JSONResponse
        from fastapi.testclient import TestClient
        import ios_runtime
        app = FastAPI()

        @app.get("/gift/room")
        def room():
            return {"room": 0}

        @app.post("/gift/send")
        def send():
            return JSONResponse({"error": "private details"}, status_code=400)

        @app.post("/users/{user_id}/edit/weapons/grant_all_missing")
        def grant():
            return {"applied": 5, "inventory_count": 99, "results": [{"weapon_id": 12345}]}

        with mock.patch.object(ios_runtime._process, "LunarLog") as log:
            client = TestClient(ios_runtime._log_edits(app))
            self.assertEqual(client.get("/gift/room?user=42").json(), {"room": 0})
            self.assertEqual(client.post("/gift/send").json(), {"error": "private details"})
            self.assertEqual(client.post("/users/42/edit/weapons/grant_all_missing").json()["applied"], 5)
            client.get("/unrelated")
        self.assertEqual(log.call_args_list, [
            mock.call(b"[Pods] gift/room HTTP 200 room=0"),
            mock.call(b"[Pods] gift/send HTTP 400"),
            mock.call(b"[Pods] grant_all_missing HTTP 200 applied=5 inventory_count=99"),
        ])

    def test_display_offers_ios_choices(self):
        # MetalFX in place of Android's upscalers, and keeping the game's shape in a window or on a TV.
        self.assertEqual([key for key, _ in android_display.UPSCALE], ["off", "metalfx"])
        self.assertEqual([key for key, _ in android_display.WINDOW], ["stretch", "fit"])

    def test_mods_messages(self):
        with mock.patch.object(android_runtime, "game_live", lambda: False):
            text = android_mods.saved_message("Saved.", True, {**android_mods.OFF})
        self.assertIn("tap Deploy", text)
        self.assertEqual(message(android_mods.redirect(message=text)), text.replace("Close Pod Programs and tap Deploy.", IOS))

    def test_in_another_language(self):
        import bunker_text
        self.addCleanup(bunker_text.use, None)
        bunker_text.use({"pods.runtime.deploy": "Feche e toque em Deploy.", "pods.runtime.restart_ios": "Feche e reinicie o jogo."})
        self.assertEqual(message(android_mods.redirect(message="Salvo. Feche e toque em Deploy.")), "Salvo. Feche e reinicie o jogo.")

    def test_new_day_message(self):
        with mock.patch.object(android_patcher, "start_new_day", lambda: None):
            text = message(android_patcher.new_day())
        self.assertTrue(text.startswith("A new day has started"), text)
        self.assertTrue(text.endswith(IOS), text)

    def test_next_day_message(self):
        import android_calendar
        state = {"loop": 1, "loopStart": android_calendar.start_of_day(1_700_000_000_000), "jumpMillis": 0, "speed": 1}
        with mock.patch.object(android_calendar, "read_state", lambda: dict(state)), \
                mock.patch.object(android_calendar, "write_state", lambda s: None), \
                mock.patch.object(android_calendar, "now_ms", lambda: 1_700_000_000_000 + 3 * android_calendar.DAY), \
                mock.patch.object(android_patcher, "start_new_day", lambda: None):
            text = message(android_calendar.calendar_next_day())
        self.assertTrue(text.startswith("It is now "), text)
        self.assertTrue(text.endswith(IOS), text)


if __name__ == "__main__":
    unittest.main()
