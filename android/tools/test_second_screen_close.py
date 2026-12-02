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
        self.assertRegex(body, r"startActivity\(intent,options\.toBundle\(\)\);\s*SecondScreenActivity\.openWithGame\(this\);\s*if \(fromSecond\(\)\) finish\(\);")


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


if __name__ == "__main__":
    unittest.main()
