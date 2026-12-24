#!/usr/bin/env python3
"""Makes a release's files: Bunker's own bundles, update.json and the notes.

  release_assets.py --version 1.0.0 --companion-apk APK --framework DIR --python DIR --out DIR

The bundles are the ones the web builder uses (web/build_site.py): the Android
launcher, the iOS launcher framework and the iOS Tools runtime. They never hold
game files or master data. update.json lists each bundle's size and SHA-256
for the launcher's self-update, and the game patch version (build_info.py).
"""

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "web"))
sys.path.insert(0, str(ROOT / "android/tools"))
import build_info  # noqa: E402
import build_site  # noqa: E402


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def make(version, companion_apk, framework_dir, python_dir, out_dir, notices=None):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(companion_apk) as companion:
        built = companion.read(build_info.VERSION_ENTRY).decode().strip()
    framework_version = json.loads((Path(framework_dir) / "build.json").read_text())["version"]
    if built != version or framework_version != version:
        raise ValueError(f"Bundles are version {built} (Android) and {framework_version} (iOS), not {version}")
    files = {
        "android": f"bunker-android-{version}.zip",
        "iosFramework": f"bunker-ios-framework-{version}.zip",
        "iosPython": f"bunker-ios-python-{version}.zip",
    }
    build_site.android_bundle(companion_apk, out / files["android"])
    build_site.folder_bundle(framework_dir, out / files["iosFramework"], "LunarTear.framework/")
    build_site.folder_bundle(python_dir, out / files["iosPython"])
    assets = {}
    for key, name in files.items():
        path = out / name
        with zipfile.ZipFile(path) as bundle:
            if any(build_site.is_master(n) for n in bundle.namelist()):
                raise ValueError(f"{name} contains master data")
        assets[key] = {"name": name, "size": path.stat().st_size, "sha256": _sha256(path)}
    if notices:
        # Named by its content: launchers download it only when it changes.
        # Launchers before 1.4 accept only notices.json and img/ in the pack they
        # update with ("notices"); a pack with the web app (web/) is listed only
        # for 1.4 and later ("noticePack"), so an older launcher keeps its pack.
        import notice_pack  # android/tools: what an Android launcher accepts in the pack it updates with

        for _ in notice_pack.entries(notices):
            pass
        with zipfile.ZipFile(notices) as pack:
            web = any(n.startswith("web/") for n in pack.namelist())
        assets["noticePack" if web else "notices"] = _named_pack(notices, out)
    update = {"version": version, "gamePatch": build_info.GAME_PATCH, "assets": assets}
    (out / "update.json").write_text(json.dumps(update, indent=1) + "\n")
    return update


def _named_pack(notices, out):
    digest = _sha256(notices)
    name = f"bunker-notices-{digest[:12]}.zip"
    shutil.copyfile(notices, out / name)
    return {"name": name, "size": (out / name).stat().st_size, "sha256": digest}


def changelog_section(text, version):
    """The CHANGELOG text under "## <version> (date)", up to the previous release."""
    m = re.search(rf"^## {re.escape(version)} \(.*?\)\n(.*?)(?=^## \d+\.\d+\.\d+ \(|\Z)", text, re.S | re.M)
    if not m:
        raise ValueError(f"CHANGELOG.md has no section for {version}")
    return unwrap(m.group(1).strip())


def downloads(version):
    """The end of the release notes: what each file is for."""
    return (
        f"### Downloads\n"
        f"- `Bunker-{version}.exe` plays the Android build on Windows, in Google's Android Emulator. "
        f"Put it in one folder with your `bunker.apk` and `resource_dump_android.7z`. "
        f"See [Windows](https://github.com/veritr1x/bunker/blob/main/docs/WINDOWS.md).\n"
        f"- `Bunker-{version}-linux-x86_64` and `Bunker-{version}-linux-arm64` do the same on Linux. "
        f"With Waydroid installed they use Waydroid: they install `bunker.apk` and put the game files "
        f"into it, with no shared folder to mount. "
        f"See [Linux](https://github.com/veritr1x/bunker/blob/main/docs/LINUX.md).\n"
        f"- The `bunker-server-{version}-*` files are the Lunar Tear server alone, for a game that runs on "
        f"the computer itself: Windows, Linux and macOS, x86-64 and ARM64. "
        f"Run one with `-data <save folder> -assets <game files folder>`.\n"
        f"- The `bunker-*.zip` files and `update.json` are for the Bunker's own updates. "
        f"You don't need to download them."
    )


def unwrap(text):
    """Joins the file's wrapped lines: GitHub release notes keep every line break."""
    out, fenced = [], False
    ordered = re.compile(r"\s*\d+\.\s")
    for line in text.split("\n"):
        if line.startswith("```"):
            fenced = not fenced
            out.append(line)
            continue
        # Only "1." interrupts a paragraph with a numbered list. Wrapped
        # sentences can end in a year or revision number followed by a period.
        continued = (
            out
            and out[-1]
            and not fenced
            and line.strip()
            and not out[-1].startswith(("#", "```"))
            and not re.match(r"\s*([-*+]|1\.)\s|#", line)
            and not (ordered.match(out[-1]) and ordered.match(line))
        )
        if continued:
            out[-1] += " " + line.strip()
        else:
            out.append(line)
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", required=True)
    p.add_argument("--companion-apk", type=Path, required=True)
    p.add_argument("--framework", type=Path, required=True)
    p.add_argument("--python", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--notices", type=Path, help="The notice pack (scripts/notices.py)")
    args = p.parse_args()
    make(args.version, args.companion_apk, args.framework, args.python, args.out, args.notices)
    notes = args.out / "notes.md"
    changes = changelog_section((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), args.version)
    notes.write_text(changes + "\n\n" + downloads(args.version) + "\n", encoding="utf-8")
    print(notes)


if __name__ == "__main__":
    main()
