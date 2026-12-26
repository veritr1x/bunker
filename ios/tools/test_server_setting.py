"""The iOS launcher's ⋮ › Server: this device, or a computer that runs bunker-server -listen.

With a computer named, Lunar Tear forwards the game's ports there (LunarForward) where it would start its own
server, and takes this device's settings from it (LunarSync); the game, the self-test and the pages still use
127.0.0.1. Without one, every path is as before.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LAUNCHER = (ROOT / "ios/launcher/LunarLauncher.m").read_text(encoding="utf-8")
REMOTE = (ROOT / "ios/launcher/LunarRemote.m").read_text(encoding="utf-8")


def body(text, signature):
    start = text.index(signature)
    return text[start : text.index("\n}\n", start)]


class TestServerSetting:
    def test_a_name_kept_in_the_defaults_empty_for_this_device(self):
        assert 'kServerKey = @"BunkerServerHost"' in REMOTE
        assert "return host.length ? host : nil;" in body(REMOTE, "NSString *LTServerHost(void)")
        ask = body(REMOTE, "void LTAskServer(")
        assert 'field.placeholder = T(@"launcher.server.this_device");' in ask
        assert re.search(r"setObject:host forKey:kServerKey\];\s*changed\(\);", ask)
        # in the Lunar Tear group; a new server takes the game's next start, as an imported save does
        assert "children:@[server, check, autoDeploy, where]" in LAUNCHER
        assert re.search(
            r"LTAskServer\(weakSelf, \^\{\s*\[weakSelf busy:[^\n]*work:\^NSString \*\{ "
            r"LunarStop\(\); return @\"\"; \} done:[^\n]*gRestartNeeded = YES;",
            LAUNCHER,
        )

    def test_deploy_forwards_and_syncs_where_it_would_start_the_server(self):
        start = body(LAUNCHER, "static NSString *StartServer(void) {")
        assert "if (!host && !AttachInPlace())" in start
        assert "if (!host && !HasCatalog())" in start
        order = [
            start.index(s) for s in ("LunarSetPortOffset(", "LTPlayOnServer(host, ToolsRoot(), gSaves, gServerRoot)", "LunarSelfTest()")
        ]
        assert order == sorted(order)
        assert "error = host ? LTPlayOnServer(" in start
        assert ": TakeString(LunarStart(" in start
        play = body(REMOTE, "NSString *LTPlayOnServer(")
        # a forward that fails is the message and nothing plays; a sync that fails leaves the files here
        assert re.search(
            r"Take\(LunarForward\(.*\)\);\s*if \(error\.length\) return error;\s*"
            r"Take\(LunarSync\(\(char \*\)toolsRoot\.fileSystemRepresentation, "
            r"\(char \*\)saves\.fileSystemRepresentation, "
            r"\(char \*\)serverRoot\.fileSystemRepresentation\)\);\s*return @\"\";",
            play,
        )
        assert "(HasCatalog() || host) ? StartServer()" in body(LAUNCHER, "static void BecameActive(void)")

    def test_a_lunar_tear_server_opens_this_devices_own_archive(self):
        # Such a server has no Archive (mobile/lunar_tear.go): the device's own, once its game files are here.
        assert '[Take(LunarServerKind()) isEqualToString:@"lunar-tear"]' in body(REMOTE, "BOOL LTServerIsLunarTear(void)")
        assert (
            "if (LTServerHost() && !(LTServerIsLunarTear() && HasCatalog() && FileSize(MasterPath()) > 0)) {"
            in body(LAUNCHER, "- (void)openArchiveAt:(NSString *)path from:(UIViewController *)presenter")
        )

    def test_pages_are_the_computers_through_the_forwarder(self):
        assert '@"http://127.0.0.1:%d", port + offset.intValue' in REMOTE
        assert 'objectForInfoDictionaryKey:@"LunarPortOffset"' in body(REMOTE, "NSString *LTServerPage(int port)")
        tools = body(LAUNCHER, "- (void)openTools")
        assert tools.index("LTToolsBrowser(LTServerPage(8090)") < tools.index("gToolsOpen = YES;")
        assert tools.index("return;") < tools.index("LTToolsStart(")
        archive = body(LAUNCHER, "- (void)openArchiveAt:")
        assert archive.index("LTArchiveBrowser(LTServerPage(8091)") < archive.index("LTArchiveStart(")
        assert "LTServerHost() ||" in body(LAUNCHER, "static void CheckArchiveIndex(void)")  # no Python here for it

    def test_what_needs_this_devices_files_is_put_away(self):
        refresh = body(LAUNCHER, "- (void)refresh")
        assert "BOOL unavailable = gImporting || gRestartNeeded || gToolsOpen || host;" in refresh  # choosing game files
        menu = body(LAUNCHER, "- (UIMenu *)optionsMenu:")
        for action in ("import_master", "import_save", "export_save"):
            assert re.search(rf'T\(@"launcher\.menu\.{action}"\), @"[a-z.]+", idle && [^,]*!host', menu)

    def test_built_into_the_framework(self):
        assert '"$root_dir/ios/launcher/LunarRemote.m"' in (ROOT / "ios/tools/build_framework.sh").read_text(encoding="utf-8")
        for name in ("LunarForward", "LunarSync"):
            assert re.search(rf"//export {name}\n", (ROOT / "overlays/server/cmd/android-bridge/main.go").read_text(encoding="utf-8"))
