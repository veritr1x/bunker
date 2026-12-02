#!/usr/bin/env python3
"""Bunker's screens opened from the second screen's Bunker tab (the launcher, Pod Programs, the Archive) sit over
the second screen on the lower display. Closing one must only finish it: the ways out they have on the main
display (the launcher brought forward, the server's process restarted) would cover or stop the running game. And
the game's Bunker button shows the Bunker tab where there is a second screen."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[2]
JAVA = ROOT / "android/app/src/main/java/org/veritr1x/bunker"


def source(name):
    return (JAVA / name).read_text(encoding="utf-8")


def method(text, signature):
    """The body of the method whose declaration starts with signature, braces matched."""
    start = text.index(signature)
    brace = text.index("{", start)
    depth, i = 0, brace
    while True:
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        if depth == 0:
            return text[brace + 1:i]
        i += 1


FROM = "getIntent().getBooleanExtra(SecondScreenActivity.FROM,false)"


class PodPrograms(unittest.TestCase):
    def setUp(self):
        self.body = method(source("ToolsActivity.java"), "private void returnToLauncher()")

    def test_closing_beside_the_game_only_finishes(self):
        # The first thing the method does; nothing before it restarts a process or opens the launcher.
        first = self.body.strip().splitlines()
        guard = next(line.strip() for line in first if not line.strip().startswith("//"))
        self.assertEqual(guard, "if(" + FROM + "&&ServerService.running){finish();return;}")

    def test_the_main_displays_way_out_is_kept(self):
        self.assertIn("RestartActivity.restart(this)", self.body)
        self.assertIn('new Intent(this,MainActivity.class).putExtra("manage",true)', self.body)

    def test_a_change_still_sends_the_game_to_its_title(self):
        # Untouched: closing Pod Programs goes through the server, which decides what happens to the game.
        self.assertIn("startService(new Intent(this,ServerService.class).setAction(ServerService.CLOSE_TOOLS));",
                      method(source("ToolsActivity.java"), "private void closeTools()"))


class Archive(unittest.TestCase):
    def test_every_way_out_only_finishes(self):
        text = source("ArchiveActivity.java")
        self.assertNotIn("MainActivity.class", text)
        self.assertNotIn("RestartActivity", text)
        self.assertIn("close.setOnClickListener(v->finish())", text)


class Launcher(unittest.TestCase):
    def setUp(self):
        self.text = source("MainActivity.java")

    def test_knows_it_was_opened_from_the_second_screen(self):
        self.assertIn("private boolean fromSecond(){return " + FROM + ";}", self.text)

    def test_has_a_close_button_there(self):
        self.assertRegex(self.text, r'if\(fromSecond\(\)\)\{Button close=look\.outlined\(Texts\.upper\(this,Texts\.t\(this,"common\.close"\)\)\);'
                                    r'[^\n]*close\.setOnClickListener\(v->finish\(\)\);')

    def test_its_screens_are_opened_as_from_the_second_screen_too(self):
        # Pod Programs or the Archive opened from that launcher must close the same way.
        self.assertIn("private Intent screen(Class<?> screen){return new Intent(this,screen).putExtra(SecondScreenActivity.FROM,fromSecond());}", self.text)
        self.assertNotRegex(self.text, r"new Intent\(this,(ToolsActivity|ArchiveActivity)\.class\)")
        self.assertEqual(self.text.count("startActivity(screen(ArchiveActivity.class))"), 2)
        self.assertEqual(self.text.count("startActivity(screen(ToolsActivity.class))"), 1)

    def test_deploy_brings_the_game_forward_on_its_own_display_and_closes(self):
        body = method(self.text, "private void openGame(boolean resume)")
        self.assertIn("if (resume || fromSecond()) intent.addFlags(Intent.FLAG_ACTIVITY_REORDER_TO_FRONT);", body)
        self.assertIn("if (fromSecond()) intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);", body)
        self.assertIn("options.setLaunchDisplayId(Display.DEFAULT_DISPLAY);", body)
        self.assertRegex(body, r"SecondScreenActivity\.openWithGame\(this\);\s*if \(fromSecond\(\)\) finish\(\);")

    def test_the_game_is_sent_to_a_display_only_from_the_lower_launcher(self):
        # From the launcher on the main display the game opens where the launcher is, as it always did (a
        # launcher on a desktop-mode monitor keeps the game there).
        body = method(self.text, "private void openGame(boolean resume)")
        self.assertRegex(body, r"if \(fromSecond\(\)\) \{[^}]*options\.setLaunchDisplayId\(Display\.DEFAULT_DISPLAY\);\s*startActivity\(intent,options\.toBundle\(\)\);\s*\}"
                               r"\s*else startActivity\(intent\);")
        self.assertEqual(body.count("setLaunchDisplayId"), 1)

    def test_changing_the_choice_closes_the_screen_only_when_no_display_fits(self):
        # Auto to On on a handheld: the screen stays. (Closed and opened in one go, the closing screen's process
        # took the new one with it.)
        body = method(self.text, "private void chooseSecond()")
        self.assertIn("if(SecondDisplay.find(this)==-1)SecondScreenActivity.close(this);\n"
                      '            else if(SecondScreenActivity.gameAlive(this))SecondScreenActivity.open(this,"map");', body)
        self.assertEqual(body.count("SecondScreenActivity.close(this)"), 1)


class BunkerButton(unittest.TestCase):
    TODAY = ('app.startActivity(new Intent(app, MainActivity.class).setAction(Intent.ACTION_VIEW).putExtra("manage", true).putExtra("fromGame", true)\n'
             "            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_REORDER_TO_FRONT));")

    def test_shows_the_bunker_tab_where_there_is_a_second_screen(self):
        body = method(source("GameProcessProvider.java"), "static void openBunker()")
        self.assertIn('if (SecondDisplay.find(app) != -1) { SecondScreenActivity.open(app, "bunker"); return; }', body)

    def test_opens_the_launcher_otherwise_as_before(self):
        body = method(source("GameProcessProvider.java"), "static void openBunker()")
        self.assertIn(self.TODAY, body)
        self.assertLess(body.index("SecondDisplay.find"), body.index("app.startActivity"))

    def test_ctrl_b_does_the_same(self):
        body = method(source("Keyboard.java"), "private void openBunker()")
        self.assertIn('if (SecondDisplay.find(activity) != -1) { SecondScreenActivity.open(activity, "bunker"); return; }', body)
        self.assertIn('activity.startActivity(new Intent(activity, MainActivity.class).putExtra("manage", true).putExtra("fromGame", true)', body)
        self.assertLess(body.index("release();"), body.index("SecondDisplay.find"))

    def test_the_second_screen_opens_its_screens_marked(self):
        text = source("SecondScreenActivity.java")
        self.assertIn("Intent intent=new Intent(SecondScreenActivity.this,screen).putExtra(FROM,true);", text)
        self.assertIn('static final String FROM="fromSecond";', text)


class SecondScreen(unittest.TestCase):
    def setUp(self):
        self.text = source("SecondScreenActivity.java")

    def test_the_game_is_brought_forward_only_when_it_is_in_front(self):
        # The player left the game for another app above and the lower screen woke: the game stays where it is.
        body = method(self.text, "private void focusGame()")
        self.assertIn("if(!SecondDisplay.inFront(gameImportance(this)))return;", body)
        self.assertLess(body.index("SecondDisplay.inFront"), body.index("moveToFront"))
        self.assertIn("static boolean inFront(int importance) { return importance <= ActivityManager.RunningAppProcessInfo.IMPORTANCE_VISIBLE; }",
                      source("SecondDisplay.java"))

    def test_it_does_not_open_when_the_choice_says_no(self):
        # The game's process keeps the choice it read at its start: asked to open after Off was chosen, the
        # screen (a new process, reading the choice now) closes itself before it shows anything.
        body = method(self.text, "@Override public void onCreate(Bundle state)")
        self.assertIn("if(SecondDisplay.find(this)==-1){", body)
        self.assertLess(body.index("SecondDisplay.find(this)==-1"), body.index("createNewFile"))
        self.assertLess(body.index("SecondDisplay.find(this)==-1"), body.index("new WebView"))

    def test_the_bunker_button_then_opens_the_launcher_as_before(self):
        body = method(self.text, "@Override public void onCreate(Bundle state)")
        refused = body[body.index("if(SecondDisplay.find(this)==-1){"):body.index("shownOn=displayId();")]
        self.assertIn('if("bunker".equals(getIntent().getStringExtra(TAB)))launcher();', refused)
        self.assertIn("finish();return;", refused)
        launcher = method(self.text, "private void launcher()")
        self.assertIn('new Intent(this,MainActivity.class).setAction(Intent.ACTION_VIEW).putExtra("manage",true).putExtra("fromGame",true)', launcher)
        self.assertIn("Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_REORDER_TO_FRONT", launcher)
        self.assertIn("options.setLaunchDisplayId(Display.DEFAULT_DISPLAY);", launcher)


if __name__ == "__main__":
    unittest.main()
