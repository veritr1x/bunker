"""The second screen (SecondScreenActivity.java): a task and a process of its own beside the game.

It runs on the second display, and never in the way of the game or its controller.
"""

import re
import xml.etree.ElementTree as ET
from pathlib import Path

import assemble_apk
import axml
import pytest
from axml import Attr, Element

ROOT = Path(__file__).resolve().parents[2]

JAVA = ROOT / "android/app/src/main/java/org/veritr1x/bunker"
ANDROID = "{http://schemas.android.com/apk/res/android}"
AFFINITY = "org.veritr1x.bunker.second"


def source(name: str) -> str:
    return (JAVA / name).read_text(encoding="utf-8")


def activity(name: str) -> dict:
    manifest = ET.parse(ROOT / "android/app/src/main/AndroidManifest.xml").getroot()  # noqa: S314 - repository manifest, trusted input
    for element in manifest.iter("activity"):
        if element.get(ANDROID + "name") == name:
            return {key.replace(ANDROID, ""): value for key, value in element.attrib.items()}
    raise AssertionError(f"the manifest has no {name}")


def method(text: str, signature: str) -> str:
    """The body of a method, from its signature to the closing brace at its own depth."""
    start = text.index(signature)
    depth, at = 0, text.index("{", start)
    for i in range(at, len(text)):
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        if depth == 0:
            return text[start : i + 1]
    raise AssertionError(signature)


class TestManifest:
    def test_a_task_and_a_process_of_its_own(self):
        declared = activity(".SecondScreenActivity")
        assert declared["process"] == ":second"
        # Bunker's other screens share the game's task; this one must not, or showing it would cover the game.
        assert declared["taskAffinity"] == AFFINITY
        assert declared["launchMode"] == "singleTask"
        assert declared["exported"] == "false"
        assert declared["resizeableActivity"] == "true"
        assert declared["excludeFromRecents"] == "true"

    def test_turning_or_resizing_keeps_the_page(self):
        changes = set(activity(".SecondScreenActivity")["configChanges"].split("|"))
        assert {"orientation", "screenSize", "screenLayout", "smallestScreenSize", "density"} <= changes

    def test_the_launcher_entry_stays_on_the_launcher(self):
        manifest = (ROOT / "android/app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")
        assert manifest.count("android.intent.category.LAUNCHER") == 1
        assert re.search(
            r'(?s)<activity android:name="\.MainActivity"[^>]*>\s*<intent-filter>\s*<action android:name="android.intent.action.MAIN"',
            manifest,
        )

    def test_a_second_copy_keeps_the_task_apart(self):
        # A copy under another App ID renames every task affinity that holds the game's package (rename_package).
        package = "com.square_enix.android_googleplay.nierspww"
        assert package not in AFFINITY

        def named(tag, name, extra=(), children=()):
            return Element(tag, [Attr.string("name", name, assemble_apk.NAME), *extra], list(children))

        game = Element(
            "manifest",
            children=[
                Element("uses-sdk"),
                Element(
                    "application",
                    children=[
                        named(
                            "activity",
                            ".GameActivity",
                            children=[Element("intent-filter", children=[named("category", "android.intent.category.LAUNCHER")])],
                        ),
                        named("activity", ".Other", [Attr.string("taskAffinity", package, 0x01010012)]),
                    ],
                ),
            ],
        )
        game.set(Attr("package", ns=None, raw=package))
        companion = Element(
            "manifest",
            children=[
                Element(
                    "application",
                    children=[
                        named("activity", "org.veritr1x.bunker.SecondScreenActivity", [Attr.string("taskAffinity", AFFINITY, 0x01010012)])
                    ],
                )
            ],
        )
        binary = [axml.serialize(axml.Document(root, [("android", axml.ANDROID_NS, 0)])) for root in (game, companion)]
        patched, _ = assemble_apk.patch_manifest(*binary, app_id="com.example.nier2")
        affinities = {e.get("taskAffinity").raw for e in axml.parse(patched).root.iter() if e.get("taskAffinity")}
        assert affinities == {AFFINITY, "com.example.nier2"}


class TestScreen:
    @pytest.fixture(autouse=True)
    def screen_source(self):
        self.text = source("SecondScreenActivity.java")

    def test_never_takes_the_controller_from_the_game(self):
        # A window that cannot take focus leaves keys and the controller with the game on the other display.
        assert "WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE" in method(self.text, "public void onCreate(Bundle state)")
        assert "extends ControllerActivity" not in self.text

    def test_hands_the_focus_back_to_the_game(self):
        # Opening on a display makes it the focused one, and this window takes no focus: without this the game
        # has none, and Unity draws nothing until it has had focus once (a black screen, seen on the emulator).
        body = method(self.text, "private void focusGame()")
        assert "getAppTasks()" in body
        assert "moveToFront()" in body
        assert "getTaskId()" in body  # never this screen's own task
        assert "focusGame" in method(self.text, "protected void onResume()")
        assert "focusGame" in method(self.text, "protected void onNewIntent(Intent intent)")

    def test_a_webview_folder_of_its_own(self):
        # One process per WebView folder: "lunar_tools" is the server's, "lunar_archive" the Archive's.
        assert 'WebView.setDataDirectorySuffix("lunar_second")' in self.text
        assert 'getModule("second_runtime").callAttr("start"' in self.text
        assert '"lunar_second="+token' in self.text

    def test_opens_only_where_a_second_display_counts(self):
        body = method(self.text, "static void open(Context context,String tab)")
        assert "SecondDisplay.find(context)" in body
        assert "setLaunchDisplayId(" in body
        assert "Intent.FLAG_ACTIVITY_NEW_TASK" in body
        for never in ("FLAG_ACTIVITY_CLEAR_TASK", "FLAG_ACTIVITY_CLEAR_TOP"):
            assert never not in self.text

    def test_says_it_is_open_while_it_is(self):
        # battle_live.c writes the fight's values only while this file is there.
        assert 'new File(FilesStore.data(context),"second.on")' in self.text
        assert "marker(this).createNewFile()" in method(self.text, "public void onCreate(Bundle state)")
        assert "marker(this).delete()" in method(self.text, "protected void onDestroy()")

    def test_leaves_when_its_display_does(self):
        assert "DisplayManager.DisplayListener" in self.text
        removed = method(self.text, "public void onDisplayRemoved(int id)")
        assert "finish()" in removed
        # Android moves a removed display's tasks to the main one: there it would cover the game.
        assert "Display.DEFAULT_DISPLAY" in method(self.text, "private boolean misplaced()")

    def test_only_its_own_pages_load(self):
        assert re.search(r"shouldOverrideUrlLoading\(WebView view,WebResourceRequest request\)\{[^}]*return !local\(", self.text)

    def test_screens_it_opens_join_its_task(self):
        body = method(self.text, "public void open(String name)")
        assert "FLAG_ACTIVITY_NEW_TASK" not in body
        assert "putExtra(FROM,true)" in body
        assert 'static final String FROM="fromSecond"' in self.text


class TestLauncher:
    def test_the_game_opens_on_the_main_display(self):
        body = method(source("MainActivity.java"), "private void openGame(boolean resume)")
        assert "setLaunchDisplayId(Display.DEFAULT_DISPLAY)" in body
        assert body.index("startActivity(intent,") < body.index("SecondScreenActivity.openWithGame(this)")

    def test_the_second_screen_waits_for_the_game(self):
        # Opened in the same moment as the game, the game's display never turned to landscape (seen on the
        # emulator: the game drawn sideways). It opens once the game's process runs and has had time to turn.
        assert "SecondScreenActivity.open(" not in method(source("MainActivity.java"), "private void openGame(boolean resume)")
        body = method(source("SecondScreenActivity.java"), "static void openWithGame(Context context)")
        assert "gameAlive(app)" in body
        assert "SETTLE_MS" in body
        assert body.index("gameAlive(app)") < body.index('open(app,"map")')

    def test_the_choice_applies_at_once(self):
        body = method(source("MainActivity.java"), "private void chooseSecond()")
        assert "SecondScreenActivity.close(this)" in body
        assert 'SecondScreenActivity.open(this,"map")' in body

    def test_ends_with_the_server_and_returns_with_the_display(self):
        text = source("ServerService.java")
        assert "SecondScreenActivity.close(this)" in method(text, "private void finishForeground()")
        assert "SecondScreenActivity.close(this)" in method(text, "public void onDestroy()")
        added = method(text, "public void onDisplayAdded(int id)")
        assert "SecondScreenActivity.gameAlive(" in added
        assert 'SecondScreenActivity.open(ServerService.this,"map")' in added
