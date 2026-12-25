"""The launcher's overview keeps its place while the server starts, a program opens, files are imported or the game must restart: the page shows each of these itself (overlays/server/mobile/overview), and neither Android nor iOS goes back to the classic page unless it is chosen or the overview cannot load."""

import json
import re
from pathlib import Path
from typing import ClassVar

import pytest

ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "overlays/server/mobile/overview"
JAVA = ROOT / "android/app/src/main/java/org/veritr1x/bunker"
IOS = (ROOT / "ios/launcher/LunarLauncher.m").read_text(encoding="utf-8")


def document():
    """home.html as page.go fills it in, for a guest."""
    words = set(re.findall(r'data-(?:t|label)="(\w+)"', (PAGE / "home.html").read_text(encoding="utf-8")))
    words |= set(re.findall(r"\bt\.(\w+)", (PAGE / "home.js").read_text(encoding="utf-8")))
    count = {"Done": 0, "Total": 0}
    player = {
        "Guest": True,
        "Name": "",
        "Level": 0,
        "Free": 0,
        "Paid": 0,
        "Gold": 0,
        "Stamina": None,
        "Story": {"Season": "", "Title": "", "Number": 0, "Progress": count},
        "Content": {"Mode": "", "Loop": 0, "Week": 0, "Weeks": 0, "Banner": "", "Items": count, "Summons": 0},
        "Daily": count,
        "Costumes": count,
        "Weapons": count,
        "Team": {"Arena": False, "Slot": 0, "Power": 0},
        "Art": {"Team": ["", "", ""]},
    }
    html = (PAGE / "home.html").read_text(encoding="utf-8")
    html = re.sub(r'<meta http-equiv="Content-Security-Policy"[^>]*>', "", html)
    return (
        html.replace("__STYLE__", (PAGE / "home.css").read_text(encoding="utf-8"))
        .replace("__MODEL__", json.dumps({"Language": "en", "Text": {w: w for w in words}, "Player": player}))
        .replace("__SCRIPT__", (PAGE / "home.js").read_text(encoding="utf-8"))
    )


class TestOverview:
    ready: ClassVar[dict[str, bool]] = {"ready": True, "canPlay": True, "canEdit": True, "canArchive": True, "canChoose": True}

    @pytest.fixture(autouse=True)
    def overview_page(self, page_factory):
        self.page = page_factory(viewport={"width": 1000, "height": 700})
        self.page.set_default_timeout(4000)
        self.page.set_content(document())

    def status(self, **state):
        assert self.page.evaluate("s => window.bunkerStatus(s)", {**self.ready, **state})

    def deploy(self):
        return self.page.locator('[data-go="deploy"]')

    def test_deploy_says_what_it_does(self):
        self.status(busy=True, canPlay=False, play="Starting")
        assert "Starting" in self.deploy().text_content()
        assert self.deploy().is_disabled()
        self.status(play="Close game")
        assert "Close game" in self.deploy().text_content()
        assert self.deploy().is_enabled()
        self.status()
        assert "deploy" in self.deploy().text_content().lower()

    def test_a_quick_step_shows_no_message_and_a_long_one_does(self):
        notice = self.page.locator("#notification")
        self.status(busy=True, notice="Opening Pod Programs")
        assert notice.is_hidden()
        self.status()
        self.page.wait_for_timeout(1500)
        assert notice.is_hidden()
        self.status(busy=True, notice="Opening Pod Programs")
        notice.wait_for(state="visible")
        self.status(notice="Something failed")  # not a step: at once
        assert "Something failed" in notice.inner_text()

    def test_a_quick_step_does_not_dim_the_page(self):
        tile = self.page.locator('[data-go="programs"]')
        self.status()
        self.status(busy=True, canPlay=False, canEdit=False, canArchive=False)
        assert tile.is_enabled()
        self.status()
        self.page.wait_for_timeout(1400)
        assert tile.is_enabled()
        self.status(busy=True, canPlay=False, canEdit=False, canArchive=False)
        self.page.wait_for_timeout(1400)
        assert tile.is_disabled()

    def test_says_when_it_has_drawn_with_its_first_status(self):
        assert not self.page.evaluate("window.bunkerDrawn")
        self.status()
        self.page.wait_for_function("window.bunkerDrawn === true")

    def test_an_import_keeps_the_setup_page_with_progress_and_cancel(self):
        first = {"ready": False, "canPlay": False, "canEdit": False, "canArchive": False}
        self.status(**first)
        assert self.deploy().is_enabled()
        self.status(
            **first | {"canChoose": False},
            busy=True,
            update={
                "title": "Importing",
                "detail": "12 GB of 20 GB",
                "progress": 60,
                "working": True,
                "actions": {"cancel": "Cancel import"},
            },
        )
        assert self.page.evaluate("document.documentElement.classList.contains('setup')")
        assert self.deploy().is_disabled()
        assert self.page.get_by_role("button", name="Cancel import").is_visible()
        assert self.page.locator("#update-meter").get_attribute("aria-valuenow") == "60"

    def test_a_server_elsewhere_keeps_the_programs_open(self):
        self.status()
        assert self.page.locator('[data-go="costumes"]').is_disabled()
        self.status(remote="my-computer")
        assert self.page.locator('[data-go="costumes"]').is_enabled()


class TestHosts:
    def test_only_the_setting_chooses_the_classic_page(self):
        assert "home.refresh(newDesign(this)," in (JAVA / "MainActivity.java").read_text(encoding="utf-8")
        assert "[self refreshOverview:LTNewDesignEnabled()];" in IOS

    def test_pod_programs_open_without_a_question(self):
        assert "launcher.ios.tools.confirm" not in IOS
        assert "launcher.ios.tools.confirm" not in (ROOT / "translations/bunker/en.json").read_text(encoding="utf-8")

    def test_ios_loads_the_overview_beside_a_starting_server(self):
        load = IOS[IOS.index("- (void)loadOverview {") :]
        load = load[: load.index("\n}\n")]
        assert "dispatch_async(gQueue" not in load

    def test_no_classic_bar_while_a_program_loads(self):
        for name in ("ToolsActivity", "ArchiveActivity"):
            assert "bar.setVisibility(waiting||" in (JAVA / f"{name}.java").read_text(encoding="utf-8")
        tools = (ROOT / "ios/launcher/LunarTools.m").read_text(encoding="utf-8")
        assert "self.bar.hidden = self.sideways || self.pageHasClose || self.waiting;" in tools
