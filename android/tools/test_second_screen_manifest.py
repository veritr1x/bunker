#!/usr/bin/env python3
"""The second screen (SecondScreenActivity.java): a task and a process of its own beside the game, on the
second display, and never in the way of the game or its controller."""
from pathlib import Path
import re
import sys
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import assemble_apk  # noqa: E402
import axml  # noqa: E402
from axml import Attr, Element  # noqa: E402

JAVA = ROOT / "android/app/src/main/java/org/veritr1x/bunker"
ANDROID = "{http://schemas.android.com/apk/res/android}"
AFFINITY = "org.veritr1x.bunker.second"


def source(name: str) -> str:
    return (JAVA / name).read_text(encoding="utf-8")


def activity(name: str) -> dict:
    manifest = ET.parse(ROOT / "android/app/src/main/AndroidManifest.xml").getroot()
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
            return text[start:i + 1]
    raise AssertionError(signature)


class Manifest(unittest.TestCase):
    def test_a_task_and_a_process_of_its_own(self):
        declared = activity(".SecondScreenActivity")
        self.assertEqual(declared["process"], ":second")
        # Bunker's other screens share the game's task; this one must not, or showing it would cover the game.
        self.assertEqual(declared["taskAffinity"], AFFINITY)
        self.assertEqual(declared["launchMode"], "singleTask")
        self.assertEqual(declared["exported"], "false")
        self.assertEqual(declared["resizeableActivity"], "true")
        self.assertEqual(declared["excludeFromRecents"], "true")

    def test_turning_or_resizing_keeps_the_page(self):
        changes = set(activity(".SecondScreenActivity")["configChanges"].split("|"))
        self.assertLessEqual({"orientation", "screenSize", "screenLayout", "smallestScreenSize", "density"}, changes)

    def test_the_launcher_entry_stays_on_the_launcher(self):
        manifest = (ROOT / "android/app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")
        self.assertEqual(manifest.count("android.intent.category.LAUNCHER"), 1)
        self.assertRegex(manifest, r'(?s)<activity android:name="\.MainActivity"[^>]*>\s*<intent-filter>\s*<action android:name="android.intent.action.MAIN"')

    def test_a_second_copy_keeps_the_task_apart(self):
        # A copy under another App ID renames every task affinity that holds the game's package (rename_package).
        package = "com.square_enix.android_googleplay.nierspww"
        self.assertNotIn(package, AFFINITY)
        def named(tag, name, extra=(), children=()):
            return Element(tag, [Attr.string("name", name, assemble_apk.NAME), *extra], list(children))
        game = Element("manifest", children=[Element("uses-sdk"), Element("application", children=[
            named("activity", ".GameActivity", children=[Element("intent-filter", children=[
                named("category", "android.intent.category.LAUNCHER")])]),
            named("activity", ".Other", [Attr.string("taskAffinity", package, 0x01010012)])])])
        game.set(Attr("package", ns=None, raw=package))
        companion = Element("manifest", children=[Element("application", children=[
            named("activity", "org.veritr1x.bunker.SecondScreenActivity", [Attr.string("taskAffinity", AFFINITY, 0x01010012)])])])
        binary = [axml.serialize(axml.Document(root, [("android", axml.ANDROID_NS, 0)])) for root in (game, companion)]
        patched, _ = assemble_apk.patch_manifest(*binary, app_id="com.example.nier2")
        affinities = {e.get("taskAffinity").raw for e in axml.parse(patched).root.iter() if e.get("taskAffinity")}
        self.assertEqual(affinities, {AFFINITY, "com.example.nier2"})


class Screen(unittest.TestCase):
    def setUp(self):
        self.text = source("SecondScreenActivity.java")

    def test_never_takes_the_controller_from_the_game(self):
        # A window that cannot take focus leaves keys and the controller with the game on the other display.
        self.assertIn("WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE", method(self.text, "public void onCreate(Bundle state)"))
        self.assertNotIn("extends ControllerActivity", self.text)

    def test_hands_the_focus_back_to_the_game(self):
        # Opening on a display makes it the focused one, and this window takes no focus: without this the game
        # has none, and Unity draws nothing until it has had focus once (a black screen, seen on the emulator).
        body = method(self.text, "private void focusGame()")
        self.assertIn("getAppTasks()", body)
        self.assertIn("moveToFront()", body)
        self.assertIn("getTaskId()", body)  # never this screen's own task
        self.assertIn("focusGame", method(self.text, "protected void onResume()"))
        self.assertIn("focusGame", method(self.text, "protected void onNewIntent(Intent intent)"))

    def test_a_webview_folder_of_its_own(self):
        # One process per WebView folder: "lunar_tools" is the server's, "lunar_archive" the Archive's.
        self.assertIn('WebView.setDataDirectorySuffix("lunar_second")', self.text)
        self.assertIn('getModule("second_runtime").callAttr("start"', self.text)
        self.assertIn('"lunar_second="+token', self.text)

    def test_opens_only_where_a_second_display_counts(self):
        body = method(self.text, "static void open(Context context,String tab)")
        self.assertIn("SecondDisplay.find(context)", body)
        self.assertIn("setLaunchDisplayId(", body)
        self.assertIn("Intent.FLAG_ACTIVITY_NEW_TASK", body)
        for never in ("FLAG_ACTIVITY_CLEAR_TASK", "FLAG_ACTIVITY_CLEAR_TOP"):
            self.assertNotIn(never, self.text)

    def test_says_it_is_open_while_it_is(self):
        # battle_live.c writes the fight's values only while this file is there.
        self.assertIn('new File(FilesStore.data(context),"second.on")', self.text)
        self.assertIn("marker(this).createNewFile()", method(self.text, "public void onCreate(Bundle state)"))
        self.assertIn("marker(this).delete()", method(self.text, "protected void onDestroy()"))

    def test_leaves_when_its_display_does(self):
        self.assertIn("DisplayManager.DisplayListener", self.text)
        removed = method(self.text, "public void onDisplayRemoved(int id)")
        self.assertIn("finish()", removed)
        # Android moves a removed display's tasks to the main one: there it would cover the game.
        self.assertIn("Display.DEFAULT_DISPLAY", method(self.text, "private boolean misplaced()"))

    def test_only_its_own_pages_load(self):
        self.assertRegex(self.text, r"shouldOverrideUrlLoading\(WebView view,WebResourceRequest request\)\{[^}]*return !local\(")

    def test_screens_it_opens_join_its_task(self):
        body = method(self.text, "public void open(String name)")
        self.assertNotIn("FLAG_ACTIVITY_NEW_TASK", body)
        self.assertIn("putExtra(FROM,true)", body)
        self.assertIn('static final String FROM="fromSecond"', self.text)


class Launcher(unittest.TestCase):
    def test_the_game_opens_on_the_main_display(self):
        body = method(source("MainActivity.java"), "private void openGame(boolean resume)")
        self.assertIn("setLaunchDisplayId(Display.DEFAULT_DISPLAY)", body)
        self.assertLess(body.index("startActivity(intent,"), body.index("SecondScreenActivity.openWithGame(this)"))

    def test_the_second_screen_waits_for_the_game(self):
        # Opened in the same moment as the game, the game's display never turned to landscape (seen on the
        # emulator: the game drawn sideways). It opens once the game's process runs and has had time to turn.
        self.assertNotIn("SecondScreenActivity.open(", method(source("MainActivity.java"), "private void openGame(boolean resume)"))
        body = method(source("SecondScreenActivity.java"), "static void openWithGame(Context context)")
        self.assertIn("gameAlive(app)", body)
        self.assertIn("SETTLE_MS", body)
        self.assertLess(body.index("gameAlive(app)"), body.index('open(app,"map")'))

    def test_the_choice_applies_at_once(self):
        body = method(source("MainActivity.java"), "private void chooseSecond()")
        self.assertIn("SecondScreenActivity.close(this)", body)
        self.assertIn('SecondScreenActivity.open(this,"map")', body)

    def test_ends_with_the_server_and_returns_with_the_display(self):
        text = source("ServerService.java")
        self.assertIn("SecondScreenActivity.close(this)", method(text, "private void finishForeground()"))
        self.assertIn("SecondScreenActivity.close(this)", method(text, "public void onDestroy()"))
        added = method(text, "public void onDisplayAdded(int id)")
        self.assertIn("SecondScreenActivity.gameAlive(", added)
        self.assertIn('SecondScreenActivity.open(ServerService.this,"map")', added)


if __name__ == "__main__":
    unittest.main()
