"""The iOS launcher's ⋮ menu: Auto deploy, as on Android (android/tools/test_android_auto_deploy.py).

On (the default), the game opens with Bunker hidden, as before; off, the Bunker menu opens over the game at
each launch until DEPLOY is tapped. Lunar Tear starts before the game either way: it must, before Unity boots.
"""

import re
from pathlib import Path

LAUNCHER = (Path(__file__).resolve().parents[2] / "ios/launcher/LunarLauncher.m").read_text(encoding="utf-8")


class TestAutoDeploy:
    def test_a_setting_on_by_default(self):
        assert re.search(
            r"static BOOL AutoDeploy\(void\) \{\s*NSNumber \*on = "
            r'\[NSUserDefaults\.standardUserDefaults objectForKey:@"BunkerAutoDeploy"\];\s*'
            r"return on \? on\.boolValue : YES;\s*\}",
            LAUNCHER,
        )

    def test_the_menu_toggles_it(self):
        assert 'AutoDeploy() ? T(@"launcher.menu.auto_deploy_on") : T(@"launcher.menu.auto_deploy_off")' in LAUNCHER
        assert re.search(
            r'BOOL on = !AutoDeploy\(\);\s*\[NSUserDefaults\.standardUserDefaults setBool:on forKey:@"BunkerAutoDeploy"\];', LAUNCHER
        )
        assert 'on ? Said(@"launcher.menu.auto_deploy_on_toast") : Said(@"launcher.menu.auto_deploy_off_toast")' in LAUNCHER
        # in the Lunar Tear group, beside starting and checking it
        assert re.search(r"children:@\[server, check, autoDeploy[,\]]", LAUNCHER)

    def test_off_opens_the_menu_at_launch(self):
        # at launch only (the constructor), not each time the app comes back
        constructor = LAUNCHER[LAUNCHER.index("static void LunarTearLoad(void)") :]
        assert re.search(r"if \(!AutoDeploy\(\)\) gOpenMenu = YES;", constructor)
        assert constructor.index("if (!AutoDeploy()) gOpenMenu = YES;") < constructor.index("NSString *error = StartServer();")
