#!/usr/bin/env python3
"""The iOS launcher's ⋮ › Server: this device, or a computer that runs bunker-server -listen. With a computer named,
Lunar Tear forwards the game's ports there (LunarForward) where it would start its own server, and takes this
device's settings from it (LunarSync); the game, the self-test and the pages still use 127.0.0.1. Without one,
every path is as before."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LAUNCHER = (ROOT / "ios/launcher/LunarLauncher.m").read_text()
REMOTE = (ROOT / "ios/launcher/LunarRemote.m").read_text()


def body(text, signature):
    start = text.index(signature)
    return text[start:text.index("\n}\n", start)]


class ServerSetting(unittest.TestCase):
    def test_a_name_kept_in_the_defaults_empty_for_this_device(self):
        self.assertIn('kServerKey = @"BunkerServerHost"', REMOTE)
        self.assertIn("return host.length ? host : nil;", body(REMOTE, "NSString *LTServerHost(void)"))
        ask = body(REMOTE, "void LTAskServer(")
        self.assertIn('field.placeholder = T(@"launcher.server.this_device");', ask)
        self.assertRegex(ask, r"setObject:host forKey:kServerKey\];\s*changed\(\);")
        # in the Lunar Tear group; a new server takes the game's next start, as an imported save does
        self.assertIn("children:@[server, check, autoDeploy, where]", LAUNCHER)
        self.assertRegex(LAUNCHER, r"LTAskServer\(weakSelf, \^\{\s*\[weakSelf busy:[^\n]*work:\^NSString \*\{ LunarStop\(\); return @\"\"; \} done:[^\n]*gRestartNeeded = YES;")

    def test_deploy_forwards_and_syncs_where_it_would_start_the_server(self):
        start = body(LAUNCHER, "static NSString *StartServer(void) {")
        self.assertIn("if (!host && !AttachInPlace())", start)
        self.assertIn("if (!host && !HasCatalog())", start)
        order = [start.index(s) for s in ("LunarSetPortOffset(", "LTPlayOnServer(host, ToolsRoot(), gSaves, gServerRoot)", "LunarSelfTest()")]
        self.assertEqual(order, sorted(order))
        self.assertIn("error = host ? LTPlayOnServer(", start)
        self.assertIn(": TakeString(LunarStart(", start)
        play = body(REMOTE, "NSString *LTPlayOnServer(")
        # a forward that fails is the message and nothing plays; a sync that fails leaves the files here
        self.assertRegex(play, r"Take\(LunarForward\(.*\)\);\s*if \(error\.length\) return error;\s*Take\(LunarSync\(\(char \*\)toolsRoot\.fileSystemRepresentation, \(char \*\)saves\.fileSystemRepresentation, \(char \*\)serverRoot\.fileSystemRepresentation\)\);\s*return @\"\";")
        self.assertIn("(HasCatalog() || host) ? StartServer()", body(LAUNCHER, "static void BecameActive(void)"))

    def test_pages_are_the_computers_through_the_forwarder(self):
        self.assertIn('@"http://127.0.0.1:%d", port + offset.intValue', REMOTE)
        self.assertIn('objectForInfoDictionaryKey:@"LunarPortOffset"', body(REMOTE, "NSString *LTServerPage(int port)"))
        tools = body(LAUNCHER, "- (void)openTools")
        self.assertLess(tools.index("LTToolsBrowser(LTServerPage(8090)"), tools.index("gToolsOpen = YES;"))
        self.assertLess(tools.index("return;"), tools.index("LTToolsStart("))
        archive = body(LAUNCHER, "- (void)openArchiveAt:")
        self.assertLess(archive.index("LTArchiveBrowser(LTServerPage(8091)"), archive.index("LTArchiveStart("))
        self.assertIn("LTServerHost() ||", body(LAUNCHER, "static void CheckArchiveIndex(void)"))  # no Python here for it

    def test_what_needs_this_devices_files_is_put_away(self):
        refresh = body(LAUNCHER, "- (void)refresh")
        self.assertIn("BOOL unavailable = gImporting || gRestartNeeded || gToolsOpen || host;", refresh)  # choosing game files
        menu = body(LAUNCHER, "- (UIMenu *)optionsMenu:")
        for action in ("import_master", "import_save", "export_save"):
            self.assertRegex(menu, rf'T\(@"launcher\.menu\.{action}"\), @"[a-z.]+", idle && [^,]*!host')

    def test_built_into_the_framework(self):
        self.assertIn('"$root_dir/ios/launcher/LunarRemote.m"', (ROOT / "ios/tools/build_framework.sh").read_text())
        for name in ("LunarForward", "LunarSync"):
            self.assertRegex((ROOT / "overlays/server/cmd/android-bridge/main.go").read_text(), rf"//export {name}\n")


if __name__ == "__main__":
    unittest.main()
