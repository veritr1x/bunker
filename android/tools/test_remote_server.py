#!/usr/bin/env python3
"""⋮ Server: a computer's name plays on its server. Deploy forwards the loopback ports to it (NativeBridge.forward)
instead of starting the server here and brings its settings (NativeBridge.sync) before the game opens; Pod Programs,
the Archive and the second screen open the computer's pages through the forwarder. Empty, nothing changes."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[2]
JAVA = ROOT / "android/app/src/main/java/org/veritr1x/bunker"


def source(name):
    return (JAVA / name).read_text(encoding="utf-8")


class Bridge(unittest.TestCase):
    def test_the_natives_match_the_jni(self):
        jni = (ROOT / "overlays/server/cmd/android-bridge/jni_android.c").read_text()
        bridge = source("NativeBridge.java")
        self.assertIn("public static native String forward(String host);", bridge)
        self.assertRegex(bridge, r"public static native String sync\(String \w+, String \w+, String \w+\);")
        self.assertIn("Java_org_veritr1x_bunker_NativeBridge_forward(JNIEnv *env, jclass type, jstring host)", jni)
        self.assertIn("Java_org_veritr1x_bunker_NativeBridge_sync(JNIEnv *env, jclass type, jstring tools, jstring saves, jstring server)", jni)


class Deploy(unittest.TestCase):
    def setUp(self):
        self.service = source("ServerService.java")

    def test_a_host_forwards_instead_of_starting(self):
        self.assertIn('error=host.isEmpty()?NativeBridge.start(FilesStore.data(this).getAbsolutePath(),FilesStore.root(this).getAbsolutePath()):NativeBridge.forward(host);', self.service)
        # the offset first, as the contract asks; a refused forward throws like a refused start
        self.assertLess(self.service.index("NativeBridge.setPortOffset(Ports.offset(this))"), self.service.index("NativeBridge.forward(host)"))

    def test_settings_come_before_the_game_and_a_failure_still_plays(self):
        sync = self.service.index("NativeBridge.sync(ToolsRuntime.directory(this).getAbsolutePath(),FilesStore.data(this).getAbsolutePath(),FilesStore.root(this).getAbsolutePath())")
        self.assertLess(self.service.index("selfTestFailure(NativeBridge.selfTest())"), sync)
        self.assertLess(sync, self.service.index('running=true;state="running";', sync))
        self.assertIn('Said.text("launcher.detail.not_synced","host",host,"error",String.valueOf(sync))', self.service)

    def test_nothing_is_prepared_here_for_a_computer(self):
        self.assertRegex(self.service, r'if\(host\.isEmpty\(\)\) \{\s*FilesStore\.ensureBootstrap\(this\);\s*FilesStore\.noticeSource\(this\);\s*if\(DataUpdate\.needed')


class Launcher(unittest.TestCase):
    def setUp(self):
        self.main = source("MainActivity.java")

    def test_the_setting(self):
        self.assertIn('getString("serverHost", "")', source("RemoteServer.java"))
        self.assertIn('putString("serverHost", host.trim())', source("RemoteServer.java"))
        self.assertIn('option(panel,menu,17,Texts.t(this,"launcher.menu.server","server",remote?RemoteServer.host(this):Texts.t(this,"launcher.server.this_device")),!busy);', self.main)
        # It can be changed while playing: what runs is stopped first.
        self.assertIn('if(running||tools){autoAttempted=true;launchWhenReady=false;run(ServerService.STOP,null);}', self.main)
        self.assertIn("RemoteServer.host(this,field.getText().toString());recreate();", self.main)
        # OK on the setting as it was stops nothing.
        self.assertIn("if(field.getText().toString().trim().equals(RemoteServer.host(this)))return;", self.main)
        self.assertIn("field.setTextColor(look.ink);field.setHintTextColor(look.mid);", self.main)  # readable on a dark dialog

    def test_what_acts_on_this_devices_files_is_hidden(self):
        self.assertIn("if(remote){((View)assetButton.getParent()).setVisibility(View.GONE);((View)archiveLine.getParent()).setVisibility(View.GONE);}", self.main)
        data = self.main[self.main.index("if(!remote){"):self.main.index('section(panel,Texts.t(this,"launcher.menu.support"));')]
        for item in ("import_master", "export_save", "import_save"):
            self.assertIn('"launcher.menu.%s"' % item, data)
        self.assertIn('if(!remote)option(panel,menu,4,Texts.t(this,"launcher.menu.log"),true);', self.main)
        self.assertIn("ready=remote||hasAssets&&hasMaster;", self.main)

    def test_deploy_while_forwarding_brings_the_settings_again(self):
        self.assertIn("if(running){launchWhenReady=false;if(remote)syncThenOpen();else openGame();}", self.main)
        body = self.main[self.main.index("private void syncThenOpen(){"):]
        body = body[:body.index("\n    }\n")]
        self.assertIn("new Thread(", body)  # not on the main thread
        sync = body.index("NativeBridge.sync(ToolsRuntime.directory(this).getAbsolutePath(),FilesStore.data(this).getAbsolutePath(),FilesStore.root(this).getAbsolutePath());")
        self.assertLess(sync, body.index("runOnUiThread(this::openGame);"))  # opened whatever sync returned


class Pages(unittest.TestCase):
    def test_the_computers_pages_open_through_the_forwarder(self):
        remote = source("RemoteServer.java")
        self.assertIn('"http://127.0.0.1:" + (8090 + Ports.offset(c))', remote)
        self.assertIn('"http://127.0.0.1:" + (8091 + Ports.offset(c))', remote)
        for screen, url in (("ToolsActivity.java", "RemoteServer.pages(this)"), ("ArchiveActivity.java", "RemoteServer.archive(this)"),
                            ("SecondScreenActivity.java", "RemoteServer.pages(this)")):
            text = source(screen)
            # opened before this device's own runtime would start, which is then left out
            self.assertRegex(text, r"if\((remote|RemoteServer\.active\(this\))\)\{\s*(loaded=true;)?origin=" + re.escape(url) + r";[^}]*return;\s*\}", screen)

    def test_pod_programs_close_without_stopping_the_forwarder(self):
        self.assertIn("if(remote)returnToLauncher();\n        else startService(new Intent(this,ServerService.class).setAction(ServerService.CLOSE_TOOLS));", source("ToolsActivity.java"))


if __name__ == "__main__":
    unittest.main()
