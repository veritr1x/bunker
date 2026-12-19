#!/usr/bin/env python3
"""Pod Programs → Controller: the settings file the game's controller code reads
(tools/controller.conf, controller_rules.c) and the page that shows the layout.

Needs fastapi (the Android Python requirements) and the prepared Tools sources (scripts/prepare.py).
"""
from pathlib import Path
import re, sys, tempfile, unittest

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "android/app/src/main/python"))

DEFAULTS = {"gamepad": "on", "cursor_speed": "normal", "dead_zone": "normal", "direct_buttons": "on", "walk_toggle": "on", "touchpad": "on", "ring_fade": "on",
            "native_movement": "off"}


class Settings(unittest.TestCase):
    def setUp(self):
        import android_controller
        self.controller = android_controller
        self.dir = tempfile.TemporaryDirectory()
        self.conf = Path(self.dir.name) / "controller.conf"

    def tearDown(self):
        self.dir.cleanup()

    def test_missing_file_gives_the_defaults(self):
        self.assertEqual(self.controller.read_settings(self.conf), DEFAULTS)

    def test_saved_choices_are_read_back_in_the_files_fixed_order(self):
        choices = {"gamepad": "off", "cursor_speed": "fast", "dead_zone": "small", "direct_buttons": "off", "walk_toggle": "off", "touchpad": "off", "ring_fade": "off",
                   "native_movement": "on"}
        self.controller.write_settings(self.conf, **choices)
        self.assertEqual(self.conf.read_text(), "gamepad=off\ncursor_speed=fast\ndead_zone=small\ndirect_buttons=off\nwalk_toggle=off\ntouchpad=off\nring_fade=off\nnative_movement=on\n")
        self.assertEqual(self.controller.read_settings(self.conf), choices)
        self.assertFalse(self.conf.with_name("controller.conf.tmp").exists())

    def test_choices_left_out_keep_their_defaults(self):
        self.controller.write_settings(self.conf, cursor_speed="slow")
        self.assertEqual(self.controller.read_settings(self.conf), {**DEFAULTS, "cursor_speed": "slow"})

    def test_an_unknown_value_or_key_is_refused_and_nothing_is_written(self):
        with self.assertRaises(ValueError):
            self.controller.write_settings(self.conf, cursor_speed="warp")
        with self.assertRaises(ValueError):
            self.controller.write_settings(self.conf, rumble="on")
        self.assertFalse(self.conf.exists())

    def test_unknown_lines_in_the_file_are_ignored(self):
        self.conf.write_text("cursor_speed=FAST\nrumble=on\r\ndead_zone = large \r\ntouchpad\n")
        self.assertEqual(self.controller.read_settings(self.conf), {**DEFAULTS, "dead_zone": "large"})

    def test_the_c_reader_and_the_page_agree_on_keys_and_values(self):
        # controller_rules.c parses the same words, and the native controller (pad-native-game.h) its own:
        # a choice the page offers must be one they know.
        cpp = root / "android/app/src/main/cpp"
        source = (cpp / "controller_rules.c").read_text() + (cpp / "pad-native-game.h").read_text()
        for key, options in self.controller.OPTIONS.items():
            self.assertTrue('"%s"' % key in source or '"%s="' % key in source, key)
            for value, _ in options:
                self.assertIn('"%s"' % value, source)


class Page(unittest.TestCase):
    def setUp(self):
        import android_controller
        self.controller = android_controller

    def render(self, pad):
        import bunker_text
        template = self.controller.templates.get_template("controller.html")
        return template.render(self.controller.page(pad, dict(DEFAULTS), touchpad=True), request=None, t=bunker_text.t)

    def test_every_row_of_the_layout_is_shown_with_the_pads_own_names(self):
        xbox, playstation = self.render("xbox"), self.render("playstation")
        self.assertEqual(len(self.controller.LAYOUT), 16)  # twelve buttons of the rules, and the four that never change
        for html in (xbox, playstation):
            for words in ("Auto-run", "Weapon skill 1", "weapon skill 2", "Character skill", "Open or close the companion skills", "companion skill 3", "Previous character",
                          "Next character", "Next target", "Double speed", "Battle menu", "Previous tab", "Next tab", "Walk on or off"):
                self.assertIn(words, html)
        # The battle menu is on the centre button that does not open the Bunker.
        row = re.search(r"<tr[^>]*>(?:(?!</tr>).)*Battle menu(?:(?!</tr>).)*</tr>", xbox, re.S).group(0)
        self.assertIn("Menu", row)
        row = re.search(r"<tr[^>]*>(?:(?!</tr>).)*Battle menu(?:(?!</tr>).)*</tr>", playstation, re.S).group(0)
        self.assertIn("Create", row)
        self.assertIn("Square", playstation)
        self.assertNotIn("Square", xbox)

    def test_the_guide_has_every_topic_with_its_pads_names_marked(self):
        xbox, playstation = self.render("xbox"), self.render("playstation")
        topics = [topic for _, group in self.controller.GUIDE for topic in group]
        self.assertEqual(len(topics), 15)
        for html in (xbox, playstation):
            self.assertEqual(html.count('class="guide-topic"'), 15)
            for title in ("Basics", "Field", "Battle", "Menus", "Choosing a character", "Companion skills", "The menu bar", "Dialogs", "Examining and talking", "The menu</h3>", "Lists"):
                self.assertIn(title, html)
            self.assertNotIn("{", re.sub(r"<style.*?</style>|<script.*?</script>", "", html, flags=re.S))  # no name left unfilled
        self.assertIn('Press <span class="key">LB</span> or <span class="key">RB</span>', xbox)
        self.assertIn('Press <span class="key">L1</span> or <span class="key">R1</span>', playstation)
        self.assertIn('<span class="key">Create</span> opens the battle menu', playstation)

    def test_every_button_a_topic_lights_is_one_the_picture_can_draw_and_the_text_can_name(self):
        template = (root / "overlays/python/web/templates/controller.html").read_text()
        named = {row["id"] for row in self.controller.LAYOUT} | {"dpad"}
        for _, group in self.controller.GUIDE:
            for topic in group:
                for button in topic["lit"]:
                    self.assertIn(button, named)
                    self.assertIn('"%s"' % button, template.split("{% macro pad_picture")[1].split("{%- endmacro %}")[0])
                self.assertIn('kind == "%s"' % topic["scene"], template)

    def test_the_bunker_button_is_lit_on_the_side_the_pad_has_it(self):
        # View is the left centre button of an Xbox pad; Options the right one of a PlayStation pad.
        def centre(html):
            topic = html.split("The Bunker</h3>")[1].split("</section>")[0]
            return re.findall(r'data-centre="(left|right)" class="(\w+)"', topic)
        self.assertEqual(centre(self.render("xbox")), [("left", "lit"), ("right", "idle")])
        self.assertEqual(centre(self.render("playstation")), [("left", "idle"), ("right", "lit")])

    def test_each_maker_has_its_own_controller_drawn(self):
        xbox, playstation = self.render("xbox"), self.render("playstation")
        # An Xbox pad has lettered buttons and its left stick above the D-pad; a PlayStation pad has
        # the four shapes, a touchpad, and both sticks side by side below.
        self.assertIn('data-pad="xbox"', xbox)
        self.assertNotIn('data-pad="playstation"', xbox)
        self.assertIn('class="surface', playstation)
        self.assertNotIn('class="surface', xbox)
        for letter in "ABXY":
            self.assertIn(">%s</text>" % letter, xbox)
        self.assertNotIn("</text>", playstation.split('data-pad="playstation"')[1].split("</svg>")[0])

    def test_the_settings_come_first_and_the_guide_folds_away(self):
        html = self.render("xbox")
        self.assertLess(html.index('name="cursor_speed"'), html.index('class="guide-topic"'))
        self.assertLess(html.index('name="cursor_speed"'), html.index("All buttons</h2>"))
        # Four sections and the table of every button: each folded until it is opened.
        folds = re.findall(r"<details class=\"fold\"( open)?>", html)
        self.assertEqual(folds, [""] * 5)
        for title in ("Basics", "Field", "Battle", "Menus", "All buttons"):
            self.assertRegex(html, r"<summary>\s*<h2[^>]*>%s</h2>" % title)

    def test_a_translation_cannot_put_markup_in_the_guide(self):
        import bunker_text
        self.addCleanup(bunker_text.use, None)
        bunker_text.use({"pods.controller.guide.target.text": "<b>{r3}</b> <script>"}, "xx")
        text = str(self.controller.guide("xbox", "xbox")[2]["topics"][4]["text"])
        self.assertEqual(text, '&lt;b&gt;<span class="key">Right stick press</span>&lt;/b&gt; &lt;script&gt;')

    def test_on_a_narrow_screen_the_table_stacks_and_does_not_scroll_sideways(self):
        html = self.render("xbox")
        self.assertNotIn("overflow-x: auto", html.split("All buttons</h2>")[1].split("</table>")[0])
        self.assertIn('class="buttons"', html)
        # Each cell carries its column's name, shown beside it once the header row is gone.
        row = re.search(r"<tr[^>]*>(?:(?!</tr>).)*Previous character(?:(?!</tr>).)*</tr>", html, re.S).group(0)
        for label in ("Field", "Battle", "Menus"):
            self.assertIn('data-label="%s"' % label, row)
        style = re.search(r"@media \(max-width: 640px\) \{[^@]*table\.buttons thead \{ display: none", html)
        self.assertTrue(style)

    def test_an_unknown_pad_shows_xbox_names(self):
        self.assertEqual(self.controller.page("gamecube", dict(DEFAULTS), touchpad=True)["pad"], "xbox")

    def test_the_touchpad_setting_is_hidden_where_the_touchpad_is_not_supported(self):
        import bunker_text
        template = self.controller.templates.get_template("controller.html")
        html = template.render(self.controller.page("xbox", dict(DEFAULTS), touchpad=False), request=None, t=bunker_text.t)
        self.assertNotIn('name="touchpad"', html)
        self.assertIn('name="touchpad"', self.render("xbox"))

    def test_the_layout_matches_the_rules_the_game_uses(self):
        # One row per button of controller_rules.c's layout table, plus the four that never change.
        source = (root / "android/app/src/main/cpp/controller_rules.c").read_text()
        table = re.search(r"layout\[PAD_BTN_COUNT\]\[3\] = \{(.*?)\};", source, re.S).group(1)
        buttons = {name.lower() for name in re.findall(r"\[PAD_BTN_(\w+)\]", table)}
        self.assertEqual(buttons - {row["id"] for row in self.controller.LAYOUT}, set())


class Desktop(unittest.TestCase):
    """Windows and Linux (reincomp) share these pages. The player there has the controls only from the
    release that says so (app.state.desktop_controller); it also has a key for every button."""
    def setUp(self):
        import android_controller
        self.controller = android_controller

    def client(self, **state):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        app = FastAPI()
        app.include_router(self.controller.router)
        for name, value in state.items():
            setattr(app.state, name, value)
        return TestClient(app)

    def shell(self, name, **state):
        import bunker_text
        request = {"cookies": {}, "app": {"state": state}}
        return self.controller.templates.get_template(name).render(request=request, t=bunker_text.t, active="", game_db_exists=True)

    def test_a_desktop_player_without_the_controls_has_no_page_and_no_way_to_it(self):
        client = self.client(desktop_pods=True)
        self.assertEqual(client.get("/controller").status_code, 404)
        self.assertEqual(client.post("/controller", data={"cursor_speed": "fast"}).status_code, 404)
        for name in ("base.html", "index.html"):
            self.assertNotIn('href="/controller"', self.shell(name, desktop_pods=True))
            self.assertIn('href="/controller"', self.shell(name, desktop_pods=True, desktop_controller="windows"))
            self.assertIn('href="/controller"', self.shell(name))  # a phone

    def test_platform(self):
        from types import SimpleNamespace as State
        self.assertEqual(self.controller.platform(State()), "phone")
        self.assertIsNone(self.controller.platform(State(desktop_pods=True)))
        self.assertIsNone(self.controller.platform(State(desktop_pods=True, desktop_controller="amiga")))
        self.assertEqual(self.controller.platform(State(desktop_pods=True, desktop_controller="windows")), "windows")
        self.assertEqual(self.controller.platform(State(desktop_pods=True, desktop_controller="linux")), "linux")

    def test_windows_shows_a_key_for_every_button_and_the_touchpad_setting(self):
        html = self.client(desktop_pods=True, desktop_controller="windows").get("/controller").text
        self.assertIn("<th>Key</th>", html)
        row = re.search(r"<tr[^>]*>(?:(?!</tr>).)*Previous character(?:(?!</tr>).)*</tr>", html, re.S).group(0)
        self.assertIn('<td data-label="Key">Q</td>', row)
        self.assertEqual(html.count('class="words keys"'), 15)  # one line of keys under each topic
        topic = html.split("Choosing a character</h3>")[1].split("</section>")[0]
        self.assertIn('<span class="key">Q</span> for LB', topic)
        self.assertIn('<span class="key">E</span> for RB', topic)
        self.assertIn('name="touchpad"', html)
        self.assertIn("The keyboard keys work either way.", html)
        self.assertIn("Cross or touchpad press", self.client(desktop_pods=True, desktop_controller="windows").get("/controller?pad=playstation").text)

    def test_linux_is_the_same_without_the_touchpad(self):
        client = self.client(desktop_pods=True, desktop_controller="linux")
        html = client.get("/controller?pad=playstation").text
        self.assertIn("<th>Key</th>", html)
        self.assertNotIn('name="touchpad"', html)
        self.assertNotIn("touchpad", html.lower())

    def test_a_phone_shows_no_keys(self):
        html = self.client().get("/controller").text
        self.assertNotIn("<th>Key</th>", html)
        self.assertNotIn('class="words keys"', html)
        self.assertNotIn("The keyboard keys work either way.", html)

    def test_the_desktop_host_takes_the_players_word_for_it(self):
        import desktop_runtime
        base = ["--data", "d", "--assets", "a", "--tools", "t", "--control", "c"]
        self.assertEqual(desktop_runtime.arguments(base)[1].controller, "")
        self.assertEqual(desktop_runtime.arguments(base + ["--controller", "linux"])[1].controller, "linux")
        source = (root / "overlays/python/desktop_runtime.py").read_text()
        self.assertIn("app.state.desktop_controller = controller", source)

    def test_lists_name_the_wheel_and_the_page_keys_not_the_movement_keys(self):
        html = self.client(desktop_pods=True, desktop_controller="windows").get("/controller").text
        topic = html.split("Lists</h3>")[1].split("</section>")[0]
        self.assertIn("mouse wheel", topic)
        self.assertNotIn("W, A, S, D", topic)
        self.assertIn("Enter", html.split("Dialogs</h3>")[1].split("</section>")[0])

    def test_every_button_has_a_key(self):
        self.assertEqual(set(self.controller.KEYS), {row["id"] for row in self.controller.LAYOUT} | {"dpad"})


if __name__ == "__main__":
    unittest.main()
