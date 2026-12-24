#!/usr/bin/env python3
"""Publish an ordered set of portable ZIPs while the multiplayer host is stopped."""

import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile

APP = Path(__file__).resolve().parents[1] / "android/app/src/main/python"
sys.path.insert(0, str(APP))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def resolve(paths, options, folder):
    from external_mods import effects, game, install_pack, read_pack, library, stories, tables  # noqa: PLC0415 - deferred so callers can configure sys.path and stubs
    from external_mods.manifest import PLATFORMS  # noqa: PLC0415 - deferred with the app modules below

    baseline = None
    catalog, files = [], {}
    for target in PLATFORMS:
        tools = folder / target / "tools"
        cache = folder / "blobs"
        cache.mkdir(exist_ok=True)
        tools.mkdir(parents=True)
        active, order, sources, conflicts = [], [], [], set()
        for path in paths:
            with path.open("rb") as stream:
                key = install_pack(tools, stream, target)
            mod, digest, assets = read_pack(library(tools, target) / key, cache, platform=target)
            if mod.stage or mod.campaign or mod.encounters or mod.native or mod.bundles or mod.techniques or mod.battleAI:
                raise ValueError(f"{key} requires a local runtime or campaign. Use a portable story, settings or table pack.")
            if set(mod.requires) - set(order):
                raise ValueError(f"Load dependencies before {key}")
            order.append(key)
            values = mod.settings({})
            values = mod.settings({}, {**values, **options.get(key, {})})
            rec = mod.resolve(values, target)
            rec.update(digest=digest, assets=assets)
            active.append(rec)
            with path.open("rb") as stream:
                sources.append(f"{mod.name} {mod.version} · {hashlib.file_digest(stream, 'sha256').hexdigest()[:12]}")
            if set(mod.conflicts).intersection(order) or key in conflicts:
                raise ValueError(f"Conflicting pack {key}")
            conflicts.update(mod.conflicts)
        if options.keys() - set(order):
            raise ValueError("Unrecognized pack in the options file")
        plan = effects.plan(active)
        shared = (tables.operations(active), plan, sources)
        if baseline is None:
            baseline, records, catalog = shared, active, sources
        if baseline != shared:
            raise ValueError(f"Server edits or gameplay rules differ for {target}. No changes applied.")
        index = stories.encode(active)
        entries = {}
        if index:
            code = sha(index)
            (cache / code).write_bytes(index)
            entries["external-scenes.bin"] = code
            for rec in active:
                for name in rec["assets"].values():
                    if not name.endswith(".wasm"):
                        entries[name] = name.split(".")[0]
        for rec in active:
            if rec.get("cameraProgram"):
                program = cache / rec["assets"][rec["cameraProgram"]]
                code = sha(program.read_bytes())
                (cache / code).write_bytes(program.read_bytes())
                entries["camera-v1.wasm"] = code
        bundle = game.encode(active, cache)
        if bundle:
            code = sha(bundle)
            (cache / code).write_bytes(bundle)
            entries[game.FILE] = code
        if (
            len(entries) > 1024
            or sum(
                (cache / (digest if name in ("external-scenes.bin", "camera-v1.wasm", game.FILE) else name)).stat().st_size
                for name, digest in entries.items()
            )
            > 256 * 1024**2
        ):
            raise ValueError("Shared media exceed 256 MiB or 1024 files")
        files[target] = entries
    return records, catalog, files


def publish(data, assets, paths, options):
    import android_runtime  # noqa: PLC0415 - deferred so tests/callers can substitute the app runtime
    from external_mods import effects, state, stories, tables, SETTINGS  # noqa: PLC0415 - deferred with the app modules

    if not (data / "multiplayer.enabled").is_file():
        raise ValueError("Create an account in a separate multiplayer directory first")
    tools = data / "shared-tools"
    config = android_runtime.configure(data, assets, tools, None)
    android_runtime.game_live = lambda: False
    if not config.find_master_data_bin().is_file():
        raise ValueError("Import master data first")
    with tempfile.TemporaryDirectory(dir=data) as scratch:
        folder = Path(scratch)
        records, catalog, files = resolve(paths, options, folder)
        old = state(tools)["active"]
        plan = effects.plan(records)
        extra = effects.files(plan)
        for name, obj in [("shared-packs.json", catalog), ("shared-media.json", files)]:
            extra.append((data / name, json.dumps(obj, sort_keys=True).encode()))
        blobs = data / "shared-blobs"
        blobs.mkdir(exist_ok=True)
        for path in (folder / "blobs").iterdir():
            path.replace(blobs / path.name)

        def commit():
            record = dict(active=records, settings=options, order=[row["id"] for row in records])
            stories.publish(tools, None, lambda: android_runtime.write_json(tools / SETTINGS, record), extra)

        changes = tables.operations(records)
        if changes != tables.operations(old) or effects.data_settings(plan[0]) != effects.data_settings(effects.plan(old)[0]):
            token = effects.candidate.set(plan)
            try:
                tables.rebuild(changes, commit)
            finally:
                effects.candidate.reset(token)
        else:
            commit()
        return catalog


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--assets", type=Path, required=True)
    ap.add_argument("--options", type=Path, help="JSON mapping pack IDs to option values")
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--pack", action="append", type=Path)
    group.add_argument("--clear", action="store_true")
    args = ap.parse_args()
    try:
        settings = json.loads(args.options.read_bytes()) if args.options else {}
        for entry in publish(args.data.resolve(), args.assets.resolve(), args.pack or [], settings):
            print(entry)
        print("Published. Start the multiplayer server to use this selection.")
    except (ValueError, OSError, RuntimeError) as error:
        ap.error(str(error))
