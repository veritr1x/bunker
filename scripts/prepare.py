#!/usr/bin/env python3
"""Assemble generated build sources from the exact submodule commits."""

from datetime import datetime
from pathlib import Path
import ast
import csv
import hashlib
import io
import json
import re
import shutil
import subprocess
import tarfile
import tempfile

from filter_catalog import generate
from language_packs import write_shipped

ROOT = Path(__file__).resolve().parents[1]
LUNAR_BASE_NAMESPACE = "lunar_base"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def relabel_lunar_base(python):
    """Move upstream Lunar Base's web/ package under lunar_base.web.

    Overlays and patches still mirror the upstream layout (web/...), so they
    are applied first. This keeps upstream's ROOT pointing at the assembled
    Python directory while making the imported package visibly upstream.
    """
    target = python / LUNAR_BASE_NAMESPACE
    target.mkdir()
    shutil.move(python / "web", target / "web")
    (target / "__init__.py").write_text(
        '"""Lunar Base files generated from the pinned upstream/lunar-base submodule."""\n',
        encoding="utf-8",
        newline="\n",
    )
    for source in (target / "web").rglob("*.py"):
        text = source.read_text(encoding="utf-8")
        text = text.replace(
            "ROOT: Path = Path(__file__).resolve().parent.parent",
            "# Bunker: assembled Python root, one level above lunar_base/ (beside top-level tools/).\n"
            "ROOT: Path = Path(__file__).resolve().parents[2]",
        )
        text = text.replace('config.ROOT / "web"', 'config.ROOT / "lunar_base" / "web"')
        text = text.replace("uvicorn web.app:app", "uvicorn lunar_base.web.app:app")
        text = re.sub(r"^(\s*from )web(?=\.|\s+import\b)", r"\1lunar_base.web", text, flags=re.MULTILINE)
        text = re.sub(r"^(\s*import )web(?=\.|\s|$)", r"\1lunar_base.web", text, flags=re.MULTILINE)
        source.write_text(text, encoding="utf-8", newline="\n")


def export(name, target, *paths):
    archive = subprocess.check_output(["git", "-C", str(ROOT / "upstream" / name), "archive", "HEAD", *paths])
    with tarfile.open(fileobj=io.BytesIO(archive)) as source:
        source.extractall(target, filter="data")


def validate_update(root: Path, previous: dict[str, str], files: dict[str, str]) -> None:
    # A file on disk is safe to replace if it matches either side of the update.
    for name in previous.keys() | files.keys():
        target = root / name
        if not target.exists() or digest(target) in (previous.get(name), files.get(name)):
            continue
        if name in previous:
            message = f"Generated file was edited: {name}. Save that edit in overlays/ before rebuilding."
        else:
            message = f"Will not replace {name}: prepare.py did not make it"
        raise RuntimeError(message)


def write_calendar_summons(server, path):
    """Ship the server's date and pairing rules without its draw tables."""
    def read(name):
        return json.loads((server / name).read_bytes())

    rules = read("summon_rules.json")
    fields = ("id", "asset", "start", "end", "pair", "jp_start", "jp_end", "jp_pair", "global_only")
    offers = []
    for row in rules["new"]:
        # Skip permanent ticket draws. Mama's Choice has two dated ticket windows.
        if row.get("end", 0) >= 4102444799000 and not row.get("prizes") and all(step["cur"] == "ticket" for step in row["steps"]):
            continue
        info = {k: row[k] for k in fields if row.get(k)}
        if row.get("retired_jumpstart"):
            info["grace"] = row["jumpstart_hours"] * 3600000
        offers.append(info)
    search = json.loads((ROOT / "android/summon-search.json").read_bytes())
    titles = {asset: value[0] for asset, value in search.items()
              if asset.startswith(("limited_", "step_up_")) and value and value[0]
              and value[0] != asset.replace("_", " ")}
    titles.update(rules["titles"])
    campaigns = read("japanese_campaigns.json")
    titles.update({row["asset"]: row["title"] for row in campaigns})
    data = {
        "titles": titles,
        "offers": offers,
        "notices": {k: [r["start"], r["end"]] for k, r in rules["rules"].items()
                    if r.get("start") and r.get("end", 0) > r["start"]},
        "launch": [[r["id"], r["asset"], r["start"], r["end"]] for r in read("japanese_launch.json")],
        "placements": [[r["id"], r["asset"], r["jp_calendar"]["start"], r["jp_calendar"]["end"]]
                       for r in campaigns if r.get("jp_calendar")],
        "homes": {str(r["id"]): [r["archive_home"], r["asset"]] for r in campaigns if r.get("archive_home")},
    }
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def write_filter_origins(path):
    """Index archived debuts even when the installed master has only the final run."""
    regions = {}
    for region, suffix in (("global", ""), ("jp", "_jp")):
        history = json.loads((ROOT / "app" / f"calendar_history{suffix}.json").read_bytes())
        events = history["tables"]["m_event_quest_chapter"]["rows"]
        regions[region] = {"q" + key: min(r[0] for r in runs) for key, runs in events.items() if len(runs) > 1}

    # A Record's shop and a Variation's ticket boxes change IDs between
    # editions. Use the schedule's links, never the translated titles.
    for schedule, prefix, ident, date in (
        ("docs/record-exchanges.csv", "shop", "Shop", "Start"),
        ("app/variation_schedule.csv", "s", "Summon", "SummonStart"),
    ):
        with (ROOT / schedule).open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        first = {}
        for row in rows:
            if row["Run"] == "1":
                key = row["Region"], row["Chapter"]
                start = int(datetime.fromisoformat(row[date]).timestamp() * 1000)
                first[key] = min(first.get(key, start), start)
        for row in rows:
            if int(row["Run"]) > 1:
                region, chapter = row["Region"], row["Chapter"]
                regions[region][prefix + row[ident]] = first[region, chapter]
    path.write_text(json.dumps(regions, sort_keys=True, separators=(",", ":")), encoding="ascii")


def earlier_runs():
    """Stable IDs for the picker, first-install patcher and server, before any names are extracted."""
    # Summon destination IDs and Bonus chapter IDs in regional release order.
    # Paid twins, simultaneous variants and distinct volumes have separate series.
    series = json.loads((ROOT / "scripts/content_runs.json").read_bytes())
    with (ROOT / "docs/record-exchanges.csv").open(encoding="utf-8", newline="") as stream:
        records = list(csv.DictReader(stream))
    result = {}
    for region in ("global", "jp"):
        titles = {}
        for row in records:
            if row["Region"] == region and row["Selection"] == "default":
                titles.setdefault(row["Record"], []).append((row["Start"], int(row["Chapter"])))
        # The compact master already keeps only the final edition per chapter
        # for Records and Variations. Some Records also changed chapters.
        chapters = {chapter for runs in titles.values() for _, chapter in runs}
        result[region] = {"record": sorted(chapters - {max(runs)[1] for runs in titles.values()})}
        for family, groups in series.items():
            runs = [*groups["both"].values(), *groups[region].values()]
            ids = [i for group in runs for i in group]
            if len(ids) != len(set(ids)) or any(len(group) < 2 for group in runs):
                raise ValueError(f"Invalid {region} {family} runs")
            result[region][family] = sorted(i for group in runs for i in group[:-1])
    return result


def bundle_event_tables(python):
    """Bundle the same quest and prize transforms for offline, browser and Pod Programs builds."""
    app = ROOT / "app"
    source = (ROOT / "scripts/patcher_events.py").read_text(encoding="utf-8")
    raw = json.loads((python / "tools/schemas.json").read_bytes())
    # Only carry the schemas referenced by the event transforms into the single-file builder.
    tables = {node.value for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Constant) and isinstance(node.value, str)
              and node.value.startswith("m_")}
    schemas = {name: (entry["class"], entry["columns"]) for name, entry in raw.items() if name in tables}
    records = {}
    for region, name in (("global", "event_runs.json"), ("jp", "event_runs_jp.json")):
        chapters = json.loads((app / name).read_bytes())["chapters"]
        # A null final entry means the installed master already carries this run.
        records[region] = {key: [runs[-1]] for key, runs in chapters.items() if runs[-1]}
    with (app / "variation_schedule.csv").open(encoding="utf-8", newline="") as stream:
        tiers = list(csv.DictReader(stream))
    catalog = json.loads((app / "variation_levels.json").read_bytes())
    target = python / "patcher/patch_masterdata.py"
    before, guard, after = target.read_text(encoding="utf-8").partition('if __name__ == "__main__":')
    if not guard:
        raise RuntimeError("Missing standalone patcher entry point")
    earlier = earlier_runs()
    (python.parent / "server/internal/masterdata/earlier_runs.json").write_text(json.dumps(earlier), encoding="ascii")
    data = f"EARLIER_RUNS = {earlier!r}\n\n\ndef _event_data():\n    return {schemas!r}, {records!r}, {tiers!r}, {catalog!r}\n\n\n"
    target.write_text(before + source + "\n\n" + data + guard + after, encoding="utf-8", newline="\n")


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
        export("lunar-tear-masterdata-patcher", patcher, "patch_masterdata.py", "config.json", "IDs.md", "LICENSE", "README.md")

        python = output / "app"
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
        # The setup program (windows/) and the server read game files with the same two packages.
        for package in ("remotefile", "bundleplatform"):
            shutil.copytree(ROOT / "windows" / package, output / "server/mobile" / package)
        shutil.copytree(ROOT / "overlays/python", python, dirs_exist_ok=True)
        # The small remote page embedded in the forwarder and the full mobile page share the rewind controls.
        shutil.copyfile(python / "web/static/js/lunar_rewind.js", output / "server/mobile/lunar_rewind.js")
        # The non-JNI Unity UI uses the same labels and traits as the Android view.
        generate(ROOT / "android/summon-search.json", output / "native/ui/filter_catalog.h")
        # Keep the desktop and iOS portrait cache restricted to the same roster.
        portraits = json.loads((ROOT / "android/summon-search.json").read_bytes())["_portraits"]
        (output / "server/mobile/filter_portraits.json").write_text(
            json.dumps(sorted(set(portraits.values()))), encoding="ascii")
        # The picker and the server must agree on the same opt-in campaigns.
        shutil.copyfile(output / "server/internal/masterdata/japanese_campaigns.json",
                        python / "japanese_campaigns.json")
        write_calendar_summons(output / "server/internal/masterdata", python / "calendar_summons.json")
        write_filter_origins(output / "server/internal/masterdata/filter_origins.json")
        shutil.copyfile(ROOT / "docs/record-exchanges.csv", python / "record_exchanges.csv")
        # The server embeds the approved quest art from the same files the Archive serves.
        shutil.copytree(ROOT / "app/archive/static/quest_art",
                        output / "server/internal/translation/quest_art")
        for asset in ("limited_12.png", "limited_16.png", "panel_11.png", "panel_12.png", "panel_16.png",
                      "title_12.png", "title_16.png"):
            shutil.copyfile(ROOT / "app/campaign_art" / asset,
                            output / "server/internal/translation/quest_art" / asset)
        # The offline launcher embeds exactly the same font files used by Pod Programs and Archive.
        shutil.copytree(python / "web/static/fonts", output / "server/mobile/overview/fonts", dirs_exist_ok=True)
        # The language packs Bunker ships, from the reviewed translations (Pod Programs › Language).
        write_shipped(ROOT / "translations", python / "shipped_languages")
        # Bunker's own English text, which Pod Programs and the Archive show (bunker_text.py).
        shutil.copyfile(ROOT / "translations/bunker/en.json", python / "bunker_en.json")
        # ... and the text the server puts into the game (internal/bunkertext).
        shutil.copyfile(ROOT / "translations/bunker/en.json", output / "server/internal/bunkertext/en.json")
        for patch in sorted((ROOT / "patches").glob("*.patch")):
            subprocess.run(["git", "apply", "--directory=" + output.relative_to(ROOT).as_posix(), str(patch)], cwd=ROOT, check=True)
        bundle_event_tables(python)
        relabel_lunar_base(python)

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
