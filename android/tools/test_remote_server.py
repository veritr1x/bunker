"""⋮ Server: a computer's name plays on its server.

Deploy forwards the loopback ports to it (NativeBridge.forward) instead of starting the server here and brings its settings (NativeBridge.sync) before the game opens; Pod Programs, the Archive and the second screen open the computer's pages through the forwarder. Empty, nothing changes.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
JAVA = ROOT / "android/app/src/main/java/org/veritr1x/bunker"


def source(name):
    return (JAVA / name).read_text(encoding="utf-8")


class TestBridge:
    def test_the_natives_match_the_jni(self):
        jni = (ROOT / "overlays/server/cmd/android-bridge/jni_android.c").read_text()
        bridge = source("NativeBridge.java")
        assert "public static native String forward(String host);" in bridge
        assert re.search(r"public static native String sync\(String \w+, String \w+, String \w+\);", bridge)
        assert "Java_org_veritr1x_bunker_NativeBridge_forward(JNIEnv *env, jclass type, jstring host)" in jni
        assert "Java_org_veritr1x_bunker_NativeBridge_sync(JNIEnv *env, jclass type, jstring tools, jstring saves, jstring server)" in jni


class TestDeploy:
    @pytest.fixture(autouse=True)
    def _server_service_fixture(self):
        self.service = source("ServerService.java")

    def test_a_host_forwards_instead_of_starting(self):
        assert (
            "error=host.isEmpty()?NativeBridge.start(FilesStore.data(this).getAbsolutePath(),FilesStore.root(this).getAbsolutePath()):NativeBridge.forward(host);"
            in self.service
        )
        # the offset first, as the contract asks; a refused forward throws like a refused start
        assert self.service.index("NativeBridge.setPortOffset(Ports.offset(this))") < self.service.index("NativeBridge.forward(host)")

    def test_settings_come_before_the_game_and_a_failure_still_plays(self):
        sync = self.service.index(
            "NativeBridge.sync(ToolsRuntime.directory(this).getAbsolutePath(),FilesStore.data(this).getAbsolutePath(),FilesStore.root(this).getAbsolutePath())"
        )
        assert self.service.index("selfTestFailure(NativeBridge.selfTest())") < sync
        assert sync < self.service.index('running=true;state="running";', sync)
        assert 'Said.text("launcher.detail.not_synced","host",host,"error",String.valueOf(sync))' in self.service

    def test_nothing_is_prepared_here_for_a_computer(self):
        assert re.search(
            r"if\(host\.isEmpty\(\)\) \{\s*FilesStore\.ensureBootstrap\(this\);\s*"
            r"FilesStore\.noticeSource\(this\);\s*if\(DataUpdate\.needed",
            self.service,
        )


class TestLauncher:
    @pytest.fixture(autouse=True)
    def _main_activity_fixture(self):
        self.main = source("MainActivity.java")

    def test_the_setting(self):
        assert 'getString("serverHost", "")' in source("RemoteServer.java")
        assert 'putString("serverHost", host.trim())' in source("RemoteServer.java")
        assert (
            'option(panel,menu,17,Texts.t(this,"launcher.menu.server","server",remote?RemoteServer.host(this):Texts.t(this,"launcher.server.this_device")),!busy);'
            in self.main
        )
        # It can be changed while playing: what runs is stopped first.
        assert "if(running||tools){autoAttempted=true;launchWhenReady=false;run(ServerService.STOP,null);}" in self.main
        assert "RemoteServer.host(this,field.getText().toString());recreate();" in self.main
        # OK on the setting as it was stops nothing.
        assert "if(field.getText().toString().trim().equals(RemoteServer.host(this)))return;" in self.main
        assert "field.setTextColor(look.ink);field.setHintTextColor(look.mid);" in self.main  # readable on a dark dialog

    def test_what_acts_on_this_devices_files_is_hidden(self):
        assert (
            "if(remote){((View)assetButton.getParent()).setVisibility(View.GONE);((View)archiveLine.getParent()).setVisibility(View.GONE);}"
            in self.main
        )
        data = self.main[self.main.index("if(!remote){") : self.main.index('section(panel,Texts.t(this,"launcher.menu.support"));')]
        for item in ("import_master", "export_save", "import_save"):
            assert f'"launcher.menu.{item}"' in data
        assert 'if(!remote)option(panel,menu,4,Texts.t(this,"launcher.menu.log"),true);' in self.main
        assert "ready=remote||hasAssets&&hasMaster;" in self.main

    def test_deploy_while_forwarding_brings_the_settings_again(self):
        assert "if(running){launchWhenReady=false;if(remote)syncThenOpen();else openGame();}" in self.main
        body = self.main[self.main.index("private void syncThenOpen(){") :]
        body = body[: body.index("\n    }\n")]
        assert "new Thread(" in body  # not on the main thread
        sync = body.index(
            "NativeBridge.sync(ToolsRuntime.directory(this).getAbsolutePath(),FilesStore.data(this).getAbsolutePath(),FilesStore.root(this).getAbsolutePath());"
        )
        assert sync < body.index("runOnUiThread(this::openGame);")  # opened whatever sync returned


class TestPages:
    def test_the_computers_pages_open_through_the_forwarder(self):
        remote = source("RemoteServer.java")
        assert '"http://127.0.0.1:" + (8090 + Ports.offset(c))' in remote
        assert '"http://127.0.0.1:" + (8091 + Ports.offset(c))' in remote
        text = source("SecondScreenActivity.java")
        # opened before this device's own runtime would start, which is then left out
        assert re.search(r"if\(RemoteServer\.active\(this\)\)\{\s*origin=RemoteServer\.pages\(this\);[^}]*return;\s*\}", text)

    def test_pod_programs_are_the_computers_unless_a_lunar_tear_server_and_the_files_are_here(self):
        text = source("ToolsActivity.java")
        remote = text[text.index("remote=RemoteServer.active(this);") : text.index("private void startOwn()")]
        assert "final String pages=RemoteServer.pages(this);" in remote
        # this device's own start only with its game files and the forwarder's Lunar Tear programs answering
        assert "final boolean own=files&&ownOnLunarTear(pages);" in remote
        assert "if(own){remote=false;startOwn();return;}" in remote
        # else the computer's pages, and this device's runtime is left out
        assert re.search(r"loaded=true;origin=pages;.*web\.loadUrl\(origin\+", remote, re.DOTALL)
        assert remote.rstrip().endswith("startOwn();\n    }\n    /** This device's own Pod Programs. */")
        assert '"/bunker/lunar/status"' in text  # only a Lunar Tear forwarder answers it with JSON
        runtime = source("ToolsRuntime.java")
        assert 'new File(FilesStore.data(context),"lunar-tear")' in runtime  # the copy of the save, never the device's own
        assert 'lunar?RemoteServer.pages(context):""' in runtime

    def test_the_archive_is_the_computers_or_this_devices_on_a_lunar_tear_server(self):
        # A Lunar Tear server as its own project runs it has no Archive: the forwarder says which server it is
        # (mobile/lunar_tear.go), and this device's own opens when its game files are here.
        text = source("ArchiveActivity.java")
        start = text.index("if(RemoteServer.active(this)){")
        remote = text[start : text.index("private void startOwn(){")]
        assert "final String remote=RemoteServer.archive(this);" in remote
        assert "final boolean own=files&&lunarTear(remote);" in remote and "final boolean files=FilesStore.ready(this);" in remote
        assert "if(own){startOwn();return;}\n                    origin=remote;" in remote
        assert 'new java.net.URL(archive+"/bunker/server")' in remote
        assert '"lunar-tear".equals(' in remote
        assert remote.rstrip().endswith("/** This device's own Archive, from its game files. */")
        assert "return;\n        }\n        startOwn();\n    }" in remote

    def test_pod_programs_close_without_stopping_the_forwarder(self):
        assert (
            "if(remote)returnToLauncher();\n        else startService(new Intent(this,ServerService.class)"
            ".setAction(ServerService.CLOSE_TOOLS));" in source("ToolsActivity.java")
        )
