"""Pod Programs → Controller: the settings file and the page that shows the layout.

The game's controller code reads tools/controller.conf (controller_rules.c).

Needs fastapi (the uv environment) and the prepared Tools sources (scripts/prepare.py).
"""

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace

import android_controller
import bunker_text
import desktop_runtime
import input_bindings
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]

DEFAULTS = {
    "gamepad": "on",
    "cursor_speed": "normal",
    "dead_zone": "normal",
    "direct_buttons": "on",
    "walk_toggle": "on",
    "touchpad": "on",
    "ring_fade": "on",
    "native_movement": "on",
}


class TestSettings:
    @pytest.fixture(autouse=True)
    def controller_settings(self):
        self.controller = android_controller
        self.dir = tempfile.TemporaryDirectory()
        try:
            self.conf = Path(self.dir.name) / "controller.conf"
            yield
        finally:
            self.dir.cleanup()

    def test_missing_file_gives_the_defaults(self):
        assert self.controller.read_settings(self.conf) == DEFAULTS

    def test_saved_choices_are_read_back_in_the_files_fixed_order(self):
        choices = {
            "gamepad": "off",
            "cursor_speed": "fast",
            "dead_zone": "small",
            "direct_buttons": "off",
            "walk_toggle": "off",
            "touchpad": "off",
            "ring_fade": "off",
            "native_movement": "off",
        }
        self.controller.write_settings(self.conf, **choices)
        expected = (
            "gamepad=off\ncursor_speed=fast\ndead_zone=small\ndirect_buttons=off\n"
            "walk_toggle=off\ntouchpad=off\nring_fade=off\nnative_movement=off\n"
        )
        assert self.conf.read_text() == expected
        assert self.controller.read_settings(self.conf) == choices
        assert not self.conf.with_name("controller.conf.tmp").exists()

    def test_choices_left_out_keep_their_defaults(self):
        self.controller.write_settings(self.conf, cursor_speed="slow")
        assert self.controller.read_settings(self.conf) == {**DEFAULTS, "cursor_speed": "slow"}

    def test_an_unknown_value_or_key_is_refused_and_nothing_is_written(self):
        with pytest.raises(ValueError, match="Unknown controller setting"):
            self.controller.write_settings(self.conf, cursor_speed="warp")
        with pytest.raises(ValueError, match="Unknown controller setting"):
            self.controller.write_settings(self.conf, rumble="on")
        assert not self.conf.exists()

    def test_unknown_lines_in_the_file_are_ignored(self):
        self.conf.write_text("cursor_speed=FAST\nrumble=on\r\ndead_zone = large \r\ntouchpad\n")
        assert self.controller.read_settings(self.conf) == {**DEFAULTS, "dead_zone": "large"}

    def test_the_c_reader_and_the_page_agree_on_keys_and_values(self):
        # controller_rules.c parses the same words, and the native controller (desktop-move.h) its own:
        # a choice the page offers must be one they know.
        cpp = ROOT / "native"
        source = (cpp / "input/controller_rules.c").read_text() + (cpp / "input/desktop-move.h").read_text()
        for key, options in self.controller.OPTIONS.items():
            assert f'"{key}"' in source or f'"{key}="' in source, key
            for value, _ in options:
                assert f'"{value}"' in source


class TestPage:
    @pytest.fixture(autouse=True)
    def controller_page(self):
        self.controller = android_controller

    @pytest.fixture
    def render_page(self, controller_page):
        def render(pad):
            template = self.controller.templates.get_template("controller.html")
            return template.render(self.controller.page(pad, dict(DEFAULTS), touchpad=True), request=None, t=bunker_text.t)

        return render

    def test_every_row_of_the_layout_is_shown_with_the_pads_own_names(self, render_page):
        xbox, playstation = render_page("xbox"), render_page("playstation")
        assert len(self.controller.LAYOUT) == 16  # twelve buttons of the rules, and the four that never change
        for html in (xbox, playstation):
            for words in (
                "Auto-run",
                "Weapon skill 1",
                "weapon skill 2",
                "Character skill",
                "Open or close the companion skills",
                "companion skill 3",
                "Previous character",
                "Next character",
                "Next target",
                "Double speed",
                "Battle menu",
                "Previous tab",
                "Next tab",
                "Walk on or off",
            ):
                assert words in html
        # The battle menu is on the centre button that does not open the Bunker.
        row = re.search(r"<tr[^>]*>(?:(?!</tr>).)*Battle menu(?:(?!</tr>).)*</tr>", xbox, re.DOTALL).group(0)
        assert "Menu" in row
        row = re.search(r"<tr[^>]*>(?:(?!</tr>).)*Battle menu(?:(?!</tr>).)*</tr>", playstation, re.DOTALL).group(0)
        assert "Create" in row
        assert "Square" in playstation
        assert "Square" not in xbox

    def test_the_guide_has_every_topic_with_its_pads_names_marked(self, render_page):
        xbox, playstation = render_page("xbox"), render_page("playstation")
        topics = [topic for _, group in self.controller.GUIDE for topic in group]
        assert len(topics) == 15
        for html in (xbox, playstation):
            assert html.count('class="guide-topic"') == 15
            for title in (
                "Basics",
                "Field",
                "Battle",
                "Menus",
                "Choosing a character",
                "Companion skills",
                "The menu bar",
                "Dialogs",
                "Examining and talking",
                "The menu</h3>",
                "Lists",
            ):
                assert title in html
            assert "{" not in re.sub(r"<style.*?</style>|<script.*?</script>", "", html, flags=re.DOTALL)  # no name left unfilled
        assert 'Press <span class="key">LB</span> or <span class="key">RB</span>' in xbox
        assert 'Press <span class="key">L1</span> or <span class="key">R1</span>' in playstation
        assert '<span class="key">Create</span> opens the battle menu' in playstation

    def test_every_button_a_topic_lights_is_one_the_picture_can_draw_and_the_text_can_name(self):
        template = (ROOT / "overlays/python/web/templates/controller.html").read_text()
        named = {row["id"] for row in self.controller.LAYOUT} | {"dpad"}
        for _, group in self.controller.GUIDE:
            for topic in group:
                for button in topic["lit"]:
                    assert button in named
                    assert f'"{button}"' in template.split("{% macro pad_picture")[1].split("{%- endmacro %}")[0]
                assert 'kind == "{}"'.format(topic["scene"]) in template

    def test_the_bunker_button_is_lit_on_the_side_the_pad_has_it(self, render_page):
        # View is the left centre button of an Xbox pad; Options the right one of a PlayStation pad.
        def centre(html):
            topic = html.split("The Bunker</h3>")[1].split("</section>")[0]
            return re.findall(r'data-centre="(left|right)" class="(\w+)"', topic)

        assert centre(render_page("xbox")) == [("left", "lit"), ("right", "idle")]
        assert centre(render_page("playstation")) == [("left", "idle"), ("right", "lit")]

    def test_each_maker_has_its_own_controller_drawn(self, render_page):
        xbox, playstation = render_page("xbox"), render_page("playstation")
        # An Xbox pad has lettered buttons and its left stick above the D-pad; a PlayStation pad has
        # the four shapes, a touchpad, and both sticks side by side below.
        assert 'data-pad="xbox"' in xbox
        assert 'data-pad="playstation"' not in xbox
        assert 'class="surface' in playstation
        assert 'class="surface' not in xbox
        for letter in "ABXY":
            assert f">{letter}</text>" in xbox
        assert "</text>" not in playstation.split('data-pad="playstation"')[1].split("</svg>")[0]

    def test_the_settings_come_first_and_the_guide_folds_away(self, render_page):
        html = render_page("xbox")
        assert html.index('name="cursor_speed"') < html.index('class="guide-topic"')
        assert html.index('name="cursor_speed"') < html.index("All buttons</h2>")
        # Four sections and the table of every button: each folded until it is opened.
        folds = re.findall(r"<details class=\"fold\"( open)?>", html)
        assert folds == [""] * 5
        for title in ("Basics", "Field", "Battle", "Menus", "All buttons"):
            assert re.search(rf"<summary>\s*<h2[^>]*>{title}</h2>", html)

    def test_a_translation_cannot_put_markup_in_the_guide(self):
        bunker_text.use({"pods.controller.guide.target.text": "<b>{r3}</b> <script>"}, "xx")
        try:
            text = str(self.controller.guide("xbox", "xbox")[2]["topics"][4]["text"])
            assert text == '&lt;b&gt;<span class="key">Right stick press</span>&lt;/b&gt; &lt;script&gt;'
        finally:
            bunker_text.use(None)

    def test_on_a_narrow_screen_the_table_stacks_and_does_not_scroll_sideways(self, render_page):
        html = render_page("xbox")
        assert "overflow-x: auto" not in html.split("All buttons</h2>")[1].split("</table>")[0]
        assert 'class="buttons"' in html
        # Each cell carries its column's name, shown beside it once the header row is gone.
        row = re.search(r"<tr[^>]*>(?:(?!</tr>).)*Previous character(?:(?!</tr>).)*</tr>", html, re.DOTALL).group(0)
        for label in ("Field", "Battle", "Menus"):
            assert f'data-label="{label}"' in row
        style = re.search(r"@media \(max-width: 640px\) \{[^@]*table\.buttons thead \{ display: none", html)
        assert style

    def test_an_unknown_pad_shows_xbox_names(self):
        assert self.controller.page("gamecube", dict(DEFAULTS), touchpad=True)["pad"] == "xbox"

    def test_the_touchpad_setting_is_hidden_where_the_touchpad_is_not_supported(self, render_page):
        template = self.controller.templates.get_template("controller.html")
        html = template.render(self.controller.page("xbox", dict(DEFAULTS), touchpad=False), request=None, t=bunker_text.t)
        assert 'name="touchpad"' not in html
        assert 'name="touchpad"' in render_page("xbox")

    def test_the_layout_matches_the_rules_the_game_uses(self):
        # One row per button of controller_rules.c's layout table, plus the four that never change.
        source = (ROOT / "native/input/controller_rules.c").read_text()
        table = re.search(r"layout\[PAD_BTN_COUNT\]\[3\] = \{(.*?)\};", source, re.DOTALL).group(1)
        buttons = {name.lower() for name in re.findall(r"\[PAD_BTN_(\w+)\]", table)}
        assert buttons - {row["id"] for row in self.controller.LAYOUT} == set()


class TestDesktop:
    """Windows and Linux (reincomp) share these pages.

    The player there has the controls only from the release that says so (app.state.desktop_controller); it also has a key for every button.
    """

    @pytest.fixture(autouse=True)
    def desktop_page(self):
        self.controller = android_controller

    @pytest.fixture
    def make_client(self, desktop_page):
        def client(**state):
            app = FastAPI()
            app.include_router(self.controller.router)
            for name, value in state.items():
                setattr(app.state, name, value)
            return TestClient(app)

        return client

    @pytest.fixture
    def render_shell(self, desktop_page):
        def shell(name, **state):
            request = {"cookies": {}, "app": {"state": state}}
            return self.controller.templates.get_template(name).render(request=request, t=bunker_text.t, active="", game_db_exists=True)

        return shell

    def test_a_desktop_player_without_the_controls_has_no_page_and_no_way_to_it(self, make_client, render_shell):
        client = make_client(desktop_pods=True)
        assert client.get("/controller").status_code == 404
        assert client.post("/controller", data={"cursor_speed": "fast"}).status_code == 404
        for name in ("base.html", "index.html"):
            assert 'href="/controller"' not in render_shell(name, desktop_pods=True)
            assert 'href="/controller"' in render_shell(name, desktop_pods=True, desktop_controller="windows")
            assert 'href="/controller"' in render_shell(name)  # a phone

    def test_platform(self):
        assert self.controller.platform(SimpleNamespace()) == "phone"
        assert self.controller.platform(SimpleNamespace(desktop_pods=True)) is None
        assert self.controller.platform(SimpleNamespace(desktop_pods=True, desktop_controller="amiga")) is None
        assert self.controller.platform(SimpleNamespace(desktop_pods=True, desktop_controller="windows")) == "windows"
        assert self.controller.platform(SimpleNamespace(desktop_pods=True, desktop_controller="linux")) == "linux"

    def test_windows_shows_a_key_for_every_button_and_the_touchpad_setting(self, make_client):
        html = make_client(desktop_pods=True, desktop_controller="windows").get("/controller").text
        assert "<th>Key</th>" in html
        row = re.search(r"<tr[^>]*>(?:(?!</tr>).)*Previous character(?:(?!</tr>).)*</tr>", html, re.DOTALL).group(0)
        assert '<td data-label="Key">Q</td>' in row
        assert html.count('class="words keys"') == 15  # one line of keys under each topic
        topic = html.split("Choosing a character</h3>")[1].split("</section>")[0]
        assert '<span class="key">Q</span> for LB' in topic
        assert '<span class="key">E</span> for RB' in topic
        assert 'name="touchpad"' in html
        assert "The keyboard keys work either way." in html
        assert (
            "Cross or touchpad press"
            in make_client(desktop_pods=True, desktop_controller="windows").get("/controller?pad=playstation").text
        )

    def test_linux_is_the_same_without_the_touchpad(self, make_client):
        client = make_client(desktop_pods=True, desktop_controller="linux")
        html = client.get("/controller?pad=playstation").text
        assert "<th>Key</th>" in html
        assert 'name="touchpad"' not in html
        assert "touchpad" not in html.lower()

    def test_a_phone_shows_no_keys(self, make_client):
        html = make_client().get("/controller").text
        assert "<th>Key</th>" not in html
        assert 'class="words keys"' not in html
        assert "The keyboard keys work either way." not in html

    def test_the_desktop_host_takes_the_players_word_for_it(self):
        base = ["--data", "d", "--assets", "a", "--tools", "t", "--control", "c"]
        assert desktop_runtime.arguments(base)[1].controller == ""
        assert desktop_runtime.arguments([*base, "--controller", "linux"])[1].controller == "linux"
        source = (ROOT / "overlays/python/desktop_runtime.py").read_text()
        assert "app.state.desktop_controller = controller" in source

    def test_lists_name_the_wheel_and_the_page_keys_not_the_movement_keys(self, make_client):
        html = make_client(desktop_pods=True, desktop_controller="windows").get("/controller").text
        topic = html.split("Lists</h3>")[1].split("</section>")[0]
        assert "mouse wheel" in topic
        assert "W, A, S, D" not in topic
        assert "Enter" in html.split("Dialogs</h3>")[1].split("</section>")[0]

    def test_use_in_the_field_is_e_on_a_computer_and_enter_on_a_phone(self, make_client):
        html = make_client(desktop_pods=True, desktop_controller="windows").get("/controller").text
        assert "On the keyboard: E or Enter." in html
        for platform, key in (("windows", "E"), ("linux", "E"), ("android", "Enter"), ("ios", "Enter")):
            data = input_bindings.layout(platform)
            assert data["keys"][data["rows"]["field"][0][2]] == key
            assert data["keys"][data["rows"]["menus"][3][2]] == "Enter"

    def test_keys_saved_while_use_was_enter_are_kept(self, tmp_path):
        slot = {name: code + 32 for name, code in input_bindings.KEYS.items()}
        conf = tmp_path / "controller.conf"
        for saved, computer in (
            # Use was moved from Enter to X.
            ({"Enter": "X"}, {"E": "X"}),
            # E was given to running, so Use stays on Enter.
            ({"R": "E"}, {"R": "E", "E": "Enter"}),
            # Neither key was touched.
            ({"M": "B"}, {"M": "B"}),
        ):
            conf.write_text("".join(f"bind.0.{slot[key]}={slot[now]}\n" for key, now in saved.items()))
            for platform, expected in (("windows", computer), ("linux", computer), ("android", saved)):
                assert input_bindings.read(conf, platform) == {f"bind.0.{slot[key]}": slot[now] for key, now in expected.items()}

    def test_every_button_has_a_key(self):
        assert set(self.controller.KEYS) == {row["id"] for row in self.controller.LAYOUT} | {"dpad"}


def slot(key):
    return input_bindings.KEYS[key] + 32


def test_the_key_that_pauses_the_story_is_the_computers_only():
    for platform, there in (("windows", True), ("linux", True), ("android", False), ("ios", False), ("switch", False)):
        actions = [row[0] for row in input_bindings.layout(platform)["rows"]["field"]]
        assert ("pause" in actions) == there


@pytest.mark.parametrize(
    ("saved", "key"),
    [
        ({"R": "P"}, "R"),  # running took P before the story could be paused
        ({"R": "P", "M": "R"}, "M"),  # and the menu took running's
        ({"R": "L"}, "P"),
        ({"R": "P", "P": "J"}, "J"),
    ],
)
def test_a_layout_saved_before_the_pause_keeps_all_its_keys(tmp_path, saved, key):
    conf = tmp_path / "controller.conf"
    conf.write_text("".join(f"bind.0.{slot(a)}={slot(b)}\n" for a, b in saved.items()))
    changes = input_bindings.read(conf, "windows")
    for name, value in saved.items():
        assert changes[f"bind.0.{slot(name)}"] == slot(value)
    assert changes.get(f"bind.0.{slot('P')}", slot("P")) == slot(key)


@pytest.mark.parametrize("platform", ["windows", "linux", "android", "ios"])
def test_a_layout_saved_before_the_camera_styles_keeps_all_its_inputs(tmp_path, platform):
    conf = tmp_path / "controller.conf"
    pads, scope = input_bindings.PADS.index, input_bindings.SCREENS.index("realtime")
    camera = [row for row in input_bindings.layout(platform)["rows"]["realtime"] if row[0] == "cameraStyle"]
    assert camera == [["cameraStyle", pads("dpad_down"), slot("C")]]
    # Attack was on D-pad down and dodge on C: the camera gets the two inputs they left.
    saved = {pads("x"): pads("dpad_down"), slot("K"): slot("C")}
    conf.write_text("".join(f"bind.{scope}.{a}={b}\n" for a, b in saved.items()))
    expected = saved | {pads("dpad_down"): pads("x"), slot("C"): slot("K")}
    assert input_bindings.read(conf, platform) == {f"bind.{scope}.{a}": b for a, b in expected.items()}
    conf.write_text("")
    assert input_bindings.read(conf, platform) == {}


class TestMouse:
    """What the mouse's buttons and wheel do on each screen, on the computers."""

    @pytest.mark.parametrize("platform", ["windows", "linux"])
    def test_left_attacks_and_right_dodges_in_real_time_and_the_rest_is_free(self, platform):
        mouse = input_bindings.layout(platform)["mouse"]
        for scope, defaults in mouse["defaults"].items():
            expected = {"left": slot("J"), "mouseRight": slot("K")} if scope == "realtime" else {}
            assert {name: key for name, key in zip(mouse["names"], defaults, strict=True) if key} == expected

    def test_every_action_but_a_step_can_be_on_the_mouse(self):
        data = input_bindings.layout("windows")
        for scope, rows in data["rows"].items():
            named = {row[0] for row in rows if row[2] in data["mouse"]["actions"][scope]}
            assert {row[0] for row in rows} - named <= {"forward", "backward", "moveLeft", "moveRight"}

    def test_what_the_mouse_already_does_is_not_offered(self):
        data = input_bindings.layout("windows")["mouse"]
        offered = {scope: [data["names"][i] for i in inputs] for scope, inputs in data["inputs"].items()}
        assert offered["realtime"] == list(input_bindings.MOUSE)
        for scope in ("field", "battle", "menus"):
            assert offered[scope] == [name for name in input_bindings.MOUSE if name != "left"]  # it taps
        assert offered["camera"] == ["mouseMiddle", "mouseBack", "mouseForward"]  # right looks, the wheel sets the speed

    @pytest.mark.parametrize("platform", ["android", "ios", "switch"])
    def test_other_devices_have_none(self, platform):
        assert "mouse" not in input_bindings.layout(platform)
        with pytest.raises(ValueError, match="Unknown binding"):
            input_bindings.validate({"mouse.3.5": slot("Q")}, platform)

    def test_choices_are_saved_and_read_back(self, tmp_path):
        conf = tmp_path / "controller.conf"
        chosen = {
            "mouse.0.1": slot("E"),  # field: right uses
            "mouse.2.5": slot("Q"),  # menus: the wheel changes the tab
            "mouse.2.6": slot("E"),
            "mouse.3.1": slot("T"),  # a battle in real time: right changes the target, and nothing on the mouse dodges
            "mouse.4.4": slot("Shift"),
        }
        android_controller.write_settings(conf, bindings=json.dumps({**chosen, "mouse.3.0": slot("J")}), device="windows")
        saved = [line for line in conf.read_text().splitlines() if line.startswith("mouse.")]
        assert saved == [f"{name}={value}" for name, value in chosen.items()]
        assert input_bindings.read(conf, "windows") == chosen
        # The form without bindings keeps them.
        android_controller.write_settings(conf, device="windows", cursor_speed="slow")
        assert input_bindings.read(conf, "windows") == chosen

    def test_an_input_can_be_without_an_action(self, tmp_path):
        conf = tmp_path / "controller.conf"
        conf.write_text("mouse.3.0=0\nmouse.3.1=0\nmouse.0.1=0\n")
        assert input_bindings.read(conf, "windows") == {"mouse.3.0": 0, "mouse.3.1": 0}

    @pytest.mark.parametrize(
        "changes",
        [
            {"mouse.3.2": slot("J")},  # attack is still on the left button
            {"mouse.3.2": slot("Q"), "mouse.3.3": slot("Q")},
            {"mouse.3.2": slot("W")},  # a step
            {"mouse.0.1": slot("J")},  # attack, in the field
            {"mouse.0.0": slot("E")},  # a tap
            {"mouse.4.1": slot("E")},  # the camera's look
            {"mouse.4.5": slot("E")},
            {"mouse.3.2": 1},  # a controller button
            {"mouse.3.2": True},
            {"mouse.3.7": slot("Q")},
            {"mouse.5.2": slot("Q")},
            {"mouse.2": slot("Q")},
        ],
    )
    def test_what_the_page_does_not_offer_is_refused(self, changes):
        with pytest.raises(ValueError, match="binding"):
            input_bindings.validate(changes, "windows")

    def test_the_player_reads_what_the_page_writes(self, tmp_path):
        # Every input of every screen with its default, then each action in turn, through control_bindings.h itself.
        if not (gcc := shutil.which("gcc") or shutil.which("cc")):
            pytest.skip("needs a C compiler")
        (tmp_path / "read.c").write_text(
            '#include "control_bindings.h"\n#include <stdlib.h>\n'
            "int main(int n,char **v) { static ControlBindings b; cb_parse(&b,v[1]);\n"
            'for (int i=0;i<CB_COUNT;++i) for (int j=0;j<CB_MOUSE;++j) printf("%d ",cb_mouse_valid(i,j)?cb_mouse(&b,i,j):-1); return n!=2; }\n'
        )
        program = tmp_path / "read"
        subprocess.run([gcc, "-I" + str(ROOT / "native/input"), str(tmp_path / "read.c"), "-o", str(program)], check=True)  # noqa: S603 - fixed test command
        mouse = input_bindings.layout("windows")["mouse"]

        def player(changes):
            text = "gamepad=on\n" + "".join(f"{name}={value}\n" for name, value in changes.items())
            return [int(word) for word in subprocess.run([program, text], check=True, capture_output=True, text=True).stdout.split()]  # noqa: S603 - fixed test command

        def page(changes):
            return [
                changes.get(f"mouse.{scope}.{i}", mouse["defaults"][name][i]) if i in mouse["inputs"][name] else -1
                for scope, name in enumerate(input_bindings.SCREENS)
                for i in range(len(input_bindings.MOUSE))
            ]

        assert player({}) == page({})
        for turn in range(max(map(len, mouse["actions"].values()))):
            changes = {}
            for scope, name in enumerate(input_bindings.SCREENS):
                actions = mouse["actions"][name]
                for i in mouse["inputs"][name]:
                    changes[f"mouse.{scope}.{i}"] = actions[(turn + i) % len(actions)] if i < len(actions) else 0
            assert player(changes) == page(changes)
            input_bindings.validate(changes, "windows")

    def test_the_page_has_the_words_for_every_input(self):
        words = (ROOT / "overlays/python/web/templates/_panel_words.html").read_text()
        for name in (*input_bindings.MOUSE, "mouse", "mouseNone", "listenMouse"):
            assert f'"{name}": t(' in words
