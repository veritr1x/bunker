"""Pod Programs' timeline links that open the Archive (ArchiveLinks.java on Android, LunarTools.m on iOS).

The Java test needs a JDK (javac and java on PATH).
"""

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
JAVA = ROOT / "android/app/src/main/java/org/veritr1x/bunker/ArchiveLinks.java"
IOS = ROOT / "ios/launcher/LunarTools.m"

CASES = {
    "bunker-archive:/schedule/summon/46": "/schedule/summon/46",
    "bunker-archive:/schedule/event/120": "/schedule/event/120",
    "bunker-archive:/schedule?tab=events&group=Variation": "/schedule?tab=events&group=Variation",
    "bunker-archive:/schedule?tab=other&group=arena": "/schedule?tab=other&group=arena",
    "bunker-archive:/schedule?tab=events&group=Record&tab=setup": None,
    "bunker-archive:/setup": None,
    "bunker-archive:/schedule/summon/46?x=1": None,
    "bunker-archive:/schedule/shop/7": "/schedule/shop/7",
    "bunker-archive:/": "/",
    "bunker-archive:/#tools=home": "/#tools=home",
    "bunker-archive:/image?path=ui%2Fphoto_gallery%2Foriginal%2Fphoto3026202.assetbundle#tools=display": (
        "/image?path=ui%2Fphoto_gallery%2Foriginal%2Fphoto3026202.assetbundle#tools=display"
    ),
    "bunker-archive:/records?tab=weapons#tools=weapons": "/records?tab=weapons#tools=weapons",
    "bunker-archive:/setup#tools=display": None,
    "bunker-archive:/records#tools=//other": None,
    "bunker-archive:/records#tools=weapons&extra=1": None,
    "bunker-archive:/characters?tab=companions": "/characters?tab=companions",
    "bunker-archive:/records?tab=reports&q=1": "/records?tab=reports&q=1",
    "bunker-archive:/records?tab=archives&q=600001": "/records?tab=archives&q=600001",
    "bunker-archive:/characters/1008": "/characters/1008",
    "bunker-archive:/story/main/1/101": "/story/main/1/101",
    "bunker-archive:/companion/cm001001": "/companion/cm001001",
    # Display's scene and shadow previews link only to original gallery photos.
    "bunker-archive:/image?path=ui%2Fphoto_gallery%2Foriginal%2Fphoto3026202.assetbundle": (
        "/image?path=ui%2Fphoto_gallery%2Foriginal%2Fphoto3026202.assetbundle"
    ),
    "bunker-archive:/image?path=ui/photo_gallery/original/photo3021303.assetbundle": (
        "/image?path=ui/photo_gallery/original/photo3021303.assetbundle"
    ),
    "bunker-archive:/image?path=ui%2Fphoto_gallery%2Foriginal%2F..%2Fsetup": None,
    "bunker-archive:/image?path=ui/photo_gallery/original/photo3024202.assetbundle&path=setup": None,
    "bunker-archive:/image?path=ui/photo_gallery/original/photo3024202Xassetbundle": None,
    "bunker-archive:/records?tab=debris&q=%E5%85%89": "/records?tab=debris&q=%E5%85%89",
    "bunker-archive:/records?tab=memoirs&q=Solemnity": "/records?tab=memoirs&q=Solemnity",
    "bunker-archive:/story/../../setup": None,
    "bunker-archive:/search?q=x#setup": None,
    "bunker-archive://evil/schedule/summon/1": None,
    "bunker-archive:/schedule/summon/": None,
    "http://127.0.0.1/schedule/summon/1": None,
    # The Content section's popup: a costume's page, a weapon in the weapon list.
    "bunker-archive:/costume/ch026005": "/costume/ch026005",
    "bunker-archive:/records?tab=weapons&q=Desolate%20Loss": "/records?tab=weapons&q=Desolate%20Loss",
    "bunker-archive:/costume/../setup": None,
    "bunker-archive:/records?tab=weapons&q=x&tab=setup": None,
    "bunker-archive:/records?tab=costumes&q=x": None,
}


@pytest.mark.skipif(not (shutil.which("javac") and shutil.which("java")), reason="needs a JDK")
class TestAndroid:
    def test_only_the_linked_pages_open(self):
        with tempfile.TemporaryDirectory() as tmp:
            main = Path(tmp) / "Main.java"
            # Each argument is a link; "-" stands for none.
            main.write_text(
                "package org.veritr1x.bunker;\npublic class Main { public static void main(String[] args) {\n"
                'for (String a : args) System.out.println(ArchiveLinks.path(a.equals("-") ? null : a));\n} }\n'
            )
            subprocess.run(["javac", "-d", tmp, str(JAVA), str(main)], check=True)  # noqa: S603, S607
            out = subprocess.run(  # noqa: S603
                ["java", "-cp", tmp, "org.veritr1x.bunker.Main", *CASES, "-"],  # noqa: S607
                check=True,
                capture_output=True,
                text=True,
            ).stdout.split("\n")[:-1]
        assert out == [str(v) if v else "null" for v in CASES.values()] + ["null"]


class TestPlatforms:
    def test_ios_uses_the_same_rule(self):
        java = re.search(r'Pattern\.compile\("(.*?)"\)', JAVA.read_text()).group(1).replace("\\\\", "\\")
        ios = re.search(r'kArchiveLink = @"(.*?)";', IOS.read_text()).group(1).replace("\\\\", "\\")
        assert java == ios
