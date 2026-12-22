#!/usr/bin/env python3
"""Assemble generated build sources from the exact submodule commits."""
from pathlib import Path
import hashlib
import io
import json
import shutil
import subprocess
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def export(name, target, *paths):
    archive = subprocess.check_output([
        "git", "-C", str(ROOT / "upstream" / name), "archive", "HEAD", *paths
    ])
    with tarfile.open(fileobj=io.BytesIO(archive)) as source:
        source.extractall(target, filter="data")


def validate_update(root: Path, previous: dict[str, str], files: dict[str, str]) -> None:
    # A checkout can update a tracked copy (desktop_runtime.py) along with
    # its overlay. It is safe if it matches either side of the update.
    for name in previous.keys() | files.keys():
        target = root / name
        if not target.exists() or digest(target) in (previous.get(name), files.get(name)):
            continue
        if name in previous:
            message = f"Generated file was edited: {name}. Save that edit in overlays/ before rebuilding."
        else:
            message = f"Will not replace {name}: prepare.py did not make it"
        raise RuntimeError(message)


def prepare():
    pins = json.loads((ROOT / "upstream.lock.json").read_text())
    for name, expected in pins.items():
        module = ROOT / "upstream" / name
        if not (module / ".git").exists():
            raise RuntimeError("Run git submodule update --init --recursive first")
        actual = subprocess.check_output(["git", "-C", str(module), "rev-parse", "HEAD"], text=True).strip()
        if actual != expected:
            raise RuntimeError(f"{name} must be pinned to {expected}; run git submodule update --init --recursive")
        dirty = subprocess.check_output(["git", "-C", str(module), "status", "--porcelain", "--untracked-files=no"], text=True)
        if dirty:
            raise RuntimeError(f"{name} has edits. Put Android changes in overlays/ or patches/.")

    work = ROOT / ".build"
    work.mkdir(exist_ok=True)
    marker = work / "prepared.json"
    previous = json.loads(marker.read_text()) if marker.exists() else {}

    with tempfile.TemporaryDirectory(prefix="prepare-", dir=work) as temp:
        stage = Path(temp)
        output = stage / "output"
        output.mkdir()
        export("lunar-tear", output, "server")
        base = stage / "base"
        export("lunar-base", base, "web", "tools", "LICENSE")
        patcher = stage / "patcher"
        export("lunar-tear-masterdata-patcher", patcher,
               "patch_masterdata.py", "config.json", "IDs.md", "LICENSE", "README.md")

        python = output / "android/app/src/main/python"
        python.mkdir(parents=True)
        shutil.copytree(base / "web", python / "web")
        (python / "tools").mkdir()
        for name in ("dump_masterdata.py", "extract_names.py", "schemas.json"):
            shutil.copy2(base / "tools" / name, python / "tools" / name)
        (python / "tools/__init__.py").touch()
        shutil.copytree(patcher, python / "patcher")
        (python / "patcher/__init__.py").touch()

        grant = output / "server/internal/lunarbase"
        grant.mkdir()
        for path in (base / "tools/grant/src").glob("*.go"):
            (grant / path.name).write_text(path.read_text().replace("package main", "package lunarbase"), newline="\n")
        shutil.copy2(base / "LICENSE", grant / "LICENSE")
        shutil.copytree(ROOT / "overlays/server", output / "server", dirs_exist_ok=True)
        shutil.copytree(ROOT / "overlays/python", python, dirs_exist_ok=True)
        # The non-JNI Unity UI uses the same labels and traits as the Android view.
        from filter_catalog import generate
        generate(ROOT / "android/summon-search.json", output / "android/app/src/main/cpp/filter_catalog.h")
        # Keep the desktop and iOS portrait cache restricted to the same roster.
        portraits = json.loads((ROOT / "android/summon-search.json").read_bytes())["_portraits"]
        (output / "server/mobile/filter_portraits.json").write_text(
            json.dumps(sorted(set(portraits.values()))), encoding="ascii")
        # The picker and the server must agree on the same opt-in campaigns.
        shutil.copyfile(output / "server/internal/masterdata/japanese_campaigns.json",
                        python / "japanese_campaigns.json")
        # The offline launcher embeds exactly the same font files used by Pod Programs and Archive.
        shutil.copytree(python / "web/static/fonts", output / "server/mobile/overview/fonts", dirs_exist_ok=True)
        # The language packs Bunker ships, from the reviewed translations (Pod Programs › Language).
        from language_packs import write_shipped
        write_shipped(ROOT / "translations", python / "shipped_languages")
        # Bunker's own English text, which Pod Programs and the Archive show (bunker_text.py).
        shutil.copyfile(ROOT / "translations/bunker/en.json", python / "bunker_en.json")
        # ... and the text the server puts into the game (internal/bunkertext).
        shutil.copyfile(ROOT / "translations/bunker/en.json", output / "server/internal/bunkertext/en.json")
        for patch in sorted((ROOT / "patches").glob("*.patch")):
            subprocess.run(["git", "apply", "--directory=" + output.relative_to(ROOT).as_posix(), str(patch)], cwd=ROOT, check=True)

        files = {str(path.relative_to(output)): digest(path) for path in output.rglob("*") if path.is_file()}
        # Validate the entire update before replacing any generated source.
        validate_update(ROOT, previous, files)
        for name in previous.keys() - files.keys():
            (ROOT / name).unlink(missing_ok=True)
        for name in files:
            target = ROOT / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(output / name, target)
        pending = marker.with_suffix(".tmp")
        pending.write_text(json.dumps(files, indent=2) + "\n")
        pending.replace(marker)
    print(f"Prepared {len(files)} files from four pinned submodules.")


if __name__ == "__main__":
    prepare()
