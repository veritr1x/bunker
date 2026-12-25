"""Local mod library shared by all players. Import never executes a mod."""

import contextlib
import hashlib
import json
import logging
import shutil
import stat
import struct
import tempfile
import time
import zipfile
from pathlib import Path

from . import bundles, effects, fields, game, stages, stories, tables, updates, workshop
from .manifest import MOBILE, PLATFORM, Manifest

ROOT = Path(__file__).parent
MAX_MANIFEST = 1024 * 1024
MAX_PACK = 256 * 1024 * 1024
SETTINGS = "external-mods.json"
LOGGER = logging.getLogger(__name__)


def state(tools):
    """Read the persisted external-mods selection and settings."""
    path = tools / SETTINGS
    return json.loads(path.read_bytes()) if path.exists() else {"active": [], "settings": {}}


def parse(raw, platform=PLATFORM):
    """Parse and validate a mod manifest from its raw JSON bytes."""
    if len(raw) > MAX_MANIFEST:
        raise ValueError("mod.json exceeds 1 MiB")
    mod = Manifest.parse_obj(json.loads(raw))
    mod.resources(platform)
    return mod


def regular(path):
    """Validate that a pack file is a regular local file and return it."""
    if path.is_symlink() or not path.is_file() or path.resolve().parent != path.parent.resolve():
        raise ValueError(f"Missing or linked file {path.name}")
    return path


def texture_pixels(header, name):
    """Validate a PNG header and return its pixel count."""
    if len(header) != 24 or header[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR":
        raise ValueError(f"Invalid texture PNG {name}")
    w, h = struct.unpack(">II", header[16:])
    if min(w, h) < 1 or max(w, h) > 1024:
        raise ValueError(f"{name} needs a texture of at most 1024 by 1024")
    return w * h


def read_pack(folder, stage=None, *, platform=PLATFORM, existing=False):
    """Digest every referenced byte. Cache only content the player explicitly applies."""
    if folder.is_symlink() or folder.resolve().parent != folder.parent.resolve():
        raise ValueError("Linked mod folders are unsupported")
    with regular(folder / "mod.json").open("rb") as stream:
        raw = stream.read(MAX_MANIFEST + 1)
    mod = parse(raw, platform)
    resources = mod.resources(platform)
    digest = hashlib.sha256(raw)
    assets = {}
    total = pixels = 0
    textures = {resources[p.texture] for parts in mod.campaign.models.values() for p in parts if p.texture} if mod.campaign else set()
    overlay = set(mod.gameProgram.images) if mod.gameProgram else set()
    pictures = []
    for name in sorted(set(resources.values())):
        path = regular(folder / name)
        total += path.stat().st_size
        if total > MAX_PACK:
            raise ValueError("Mod assets exceed 256 MiB")
        with path.open("rb") as stream:
            if name == mod.cameraProgram or (mod.gameProgram and name == mod.gameProgram.file):
                fields.program(stream.read(512 * 1024 + 1))
                stream.seek(0)
            if name in overlay:
                pictures.append((name, stream.read(game.MAX_IMAGE_BYTES + 1)))
                game.images(pictures)
                stream.seek(0)
            if name in textures:
                if path.stat().st_size > 8 * 1024 * 1024:
                    raise ValueError(f"Texture {name} exceeds 8 MiB")
                pixels += texture_pixels(stream.read(24), name)
                if pixels > 4 * 1024 * 1024:
                    raise ValueError("Total model textures exceed four megapixels")
                stream.seek(0)
            if name.lower().endswith(".bundle") and platform in MOBILE:
                bundles.read(stream, platform, name)
                stream.seek(0)
            elif name.lower().endswith(".bundle"):
                if stream.read(8) != b"UnityFS\0":
                    raise ValueError(f"{name} is not a UnityFS desktop bundle")
                stream.seek(0)
            if stage is not None:
                with tempfile.NamedTemporaryFile(dir=stage, delete=False) as temp:
                    shutil.copyfileobj(stream, temp)
                path = Path(temp.name)
            with path.open("rb") as source:
                sha = hashlib.file_digest(source, "sha256").hexdigest()
        asset = sha + Path(name).suffix.lower()
        if stage is not None:
            target = stage / asset
            identical = False
            if target.is_file():
                with regular(target).open("rb") as cached:
                    identical = hashlib.file_digest(cached, "sha256").hexdigest() == sha
            if identical:
                path.unlink()
            else:
                path.replace(target)
        digest.update(bytes.fromhex(sha))
        assets[name] = asset
    selected = {key: assets[path] for key, path in resources.items()}
    if isinstance(mod.stage, fields.Stage):
        stages.verify(mod, platform, selected, folder, stage)
    elif mod.stage and platform in MOBILE and not existing:
        raise ValueError("This older pack requires a built-in scene. Import the portable field edition.")
    return mod, digest.hexdigest(), selected


def library(tools, platform=PLATFORM):
    """Return the local mod library directory, rejecting linked parents."""
    parent = tools if platform in MOBILE else tools.parent
    root = parent / "mods"
    root.mkdir(exist_ok=True)
    if root.is_symlink() or root.resolve().parent != parent.resolve():
        raise ValueError("The mods directory must be local")
    return root


def scan(tools, platform=PLATFORM):
    """Read every installed pack folder and collect valid mods and errors."""
    found, errors, duplicates = {}, [], set()
    for folder in sorted(library(tools, platform).iterdir()):
        if not folder.is_dir() or folder.name.startswith("."):
            continue
        try:
            mod, digest, _ = read_pack(folder, platform=platform, existing=True)
        except (OSError, ValueError, RecursionError, RuntimeError) as exc:
            errors.append(f"{folder.name} · {str(exc)[:400]}")
            continue
        if mod.id in duplicates or mod.id in found:
            duplicates.add(mod.id)
            found.pop(mod.id, None)
            error = f"Duplicate ID {mod.id}. Keep only one copy."
            errors.append(f"{folder.name} · {error[:400]}")
            continue
        found[mod.id] = (mod, digest, folder)
    return found, errors


def install_pack(tools, stream, platform=PLATFORM, *, review=""):
    """Extract and validate a ZIP pack into the library without trusting archive paths."""
    root = library(tools, platform)
    with tempfile.TemporaryDirectory(dir=root, prefix=".import-") as tmp:
        folder = Path(tmp) / "pack"
        folder.mkdir()
        with zipfile.ZipFile(stream) as archive:
            # Do not extract user paths. Only read named, validated files next to mod.json.
            entries = archive.infolist()
            manifests = [e for e in entries if e.filename.split("/")[-1] == "mod.json"]
            if len(manifests) != 1 or len(entries) > 1024:
                raise ValueError("Choose a ZIP with one mod.json and at most 1024 entries")
            info = manifests[0]
            if len({e.filename.lower() for e in entries}) != len(entries):
                raise ValueError("Duplicate ZIP names or filenames differing only in case")
            if any(stat.S_ISLNK(e.external_attr >> 16) for e in entries):
                raise ValueError("Linked files are unsupported")
            if info.file_size > MAX_MANIFEST:
                raise ValueError("mod.json exceeds 1 MiB")
            raw = archive.read(info)
            mod = parse(raw, platform)
            (folder / "mod.json").write_bytes(raw)
            size = 0
            for name in mod.files(platform):
                try:
                    asset = archive.getinfo(info.filename[: -len("mod.json")] + name)
                except KeyError:
                    raise ValueError(f"Missing {name}") from None
                size += asset.file_size
                if size > MAX_PACK:
                    raise ValueError("Mod assets exceed 256 MiB")
                with archive.open(asset) as source, (folder / name).open("xb") as dest:
                    shutil.copyfileobj(source, dest)
        mod, digest, _ = read_pack(folder, platform=platform)
        return updates.install(tools, root, folder, mod, digest, platform, review)


def remove_pack(tools, key, digest, platform=PLATFORM, *, prior=""):
    """Remove only a reviewed, inactive install from the mobile app's private library."""
    if platform not in MOBILE:
        raise ValueError("Manage desktop packs in your mods folder.")
    if any(item["id"] == key for item in state(tools)["active"]):
        raise ValueError("Disable this mod and apply changes before removing it.")
    root = library(tools, platform)
    found, _ = scan(tools, platform)
    if key not in found or digest != found[key][1]:
        raise ValueError("The mod changed. Refresh and try again.")
    mod, _, folder = found[key]
    if folder != root / key:
        raise ValueError("Remove this folder manually.")
    updates.exact(folder, mod, platform)
    old = updates.previous(root, key, platform, verify=True)
    if prior != (old["digest"] if old else ""):
        raise ValueError("Previous version changed. Refresh and try again.")
    with tempfile.TemporaryDirectory(dir=root, prefix=".remove-") as tmp:
        if old:
            updates.backup(root, key, prior).rename(Path(tmp) / "previous")
        try:
            folder.rename(Path(tmp) / "pack")
        except BaseException:
            if old:
                (Path(tmp) / "previous").rename(updates.backup(root, key, prior))
            raise


def catalog(tools, platform=PLATFORM):
    """Build the mod manager catalogue with current pack state and errors."""
    current = state(tools)
    found, errors = scan(tools, platform)
    active = {m["id"]: m for m in current["active"]}
    rows = []
    costumes = None
    for key in dict.fromkeys([*current.get("order", []), *active, *found]):
        if key not in found:
            if key in active:
                errors.append(f"{key} is active but missing or invalid. Apply to deactivate it.")
            continue
        mod, digest, folder = found[key]
        row = mod.dict(
            exclude={
                "scenes",
                "characters",
                "patches",
                "native",
                "bundles",
                "variants",
                "stage",
                "effects",
                "rules",
                "camera",
                "battleAI",
                "campaign",
                "encounters",
                "techniques",
            }
        )
        if any(opt.type == "costume" for opt in mod.options.values()):
            costumes = costumes or effects.costume_choices()
            for actor, target in mod.effects.get("storyCharacters", {}).items():
                if hasattr(target, "option"):
                    option = row["options"][target.option]
                    if option["type"] == "costume":
                        name = costumes["roles"].get(actor, f"Role {actor}")
                        option["label"] = option["label"].replace("{role}", name)
        saved = active.get(key, {})
        try:
            row["previous"] = updates.previous(folder.parent, key, platform)
        except (OSError, RuntimeError, ValueError, RecursionError) as exc:
            errors.append(f"{key} · {str(exc)[:400]}")
        row.update(
            digest=digest,
            native=mod.native.get(platform),
            enabled=bool(saved),
            revision=mod.campaign.revision if mod.campaign else None,
            changed=bool(saved and saved["digest"] != digest),
            values=mod.settings(current["settings"].get(key, {})),
            tables=list(
                dict.fromkeys(
                    [p.table for p in mod.patches if not p.platforms or platform in p.platforms]
                    + ([p["table"] for p in mod.encounters.patches()] if mod.encounters else [])
                )
            ),
            field=bool(mod.stage),
            controls=effects.describe(mod),
            claims=effects.claims(mod),
            changesData=bool(mod.effects.keys() & {*effects.DATA, "storyCharacter"}),
            deviceSettings=bool(mod.effects.keys() & effects.PLAYER.keys() or mod.camera or mod.battleAI or mod.techniques),
            bundles=list(mod.bundles.get(platform, {})),
            cast=[c.name for c in mod.characters.values()],
            scenes=len(mod.scenes),
            inGame=saved.get("menu", []),
            folder=folder.name,
        )
        rows.append(row)
    restore = False
    if any(m.get("effects") or m.get("rules") or m.get("campaign") or m.get("battleAI") or m.get("techniques") for m in current["active"]):
        restore = any(
            (path.read_bytes() if path.is_file() else None) != expected
            for path, expected in effects.files(effects.plan(current["active"])) + workshop.derived(current["active"])
        )
    return {
        "mods": rows,
        "errors": errors,
        "platform": platform,
        "mobile": platform in MOBILE,
        "costumes": costumes,
        "restore": restore,
        "folder": "" if platform in MOBILE else str(library(tools, platform)),
        "active": list(active),
    }


def activate(tools, choices, platform=PLATFORM):
    """Apply selected mods, regenerate derived game data, and publish settings."""
    import android_runtime  # noqa: PLC0415 - deferred so the host runtime is resolved when publishing

    current = state(tools)
    found, _ = scan(tools, platform)
    enabled = [item.id for item in choices if item.enabled]
    if len({item.id for item in choices}) != len(choices):
        raise ValueError("Duplicate selection")
    active, settings = [], current["settings"].copy()
    cache = tools / "external-files"
    cache.mkdir(exist_ok=True)
    for item in choices:
        if item.id not in found:
            raise ValueError(f"Refresh the list. {item.id} is unavailable.")
        mod, digest, folder = found[item.id]
        if item.digest != digest:
            raise ValueError(f"{item.id} changed. Refresh and review the new version.")
        settings[item.id] = mod.settings({}, item.values)
        if not item.enabled:
            continue
        for dep in mod.requires:
            if dep not in enabled[: len(active)]:
                raise ValueError(f"Load {dep} before {item.id}")
        for other in mod.conflicts:
            if other in enabled:
                raise ValueError(f"{item.id} conflicts with {other}")
        if platform in mod.native and item.trust != digest:
            raise ValueError(f"{item.id} requires permission to run native code")
        _, staged, assets = read_pack(folder, cache, platform=platform)
        if staged != digest:
            raise ValueError(f"{item.id} changed while applying")
        record = mod.resolve(settings[item.id], platform)
        if mod.campaign:
            prior = next((m.get("campaign") or {} for m in current["active"] if m["id"] == item.id), {})
            if prior.get("revision") != mod.campaign.revision or not record["menu"]:
                prior = {}
            record["campaign"]["since"] = prior.get("since", time.time_ns())
        record["bundles"] = {source: assets[name] for source, name in mod.bundles.get(platform, {}).items()}
        if platform in mod.native:
            record["native"] = assets[mod.native[platform]]
        elif isinstance(mod.stage, fields.Stage):
            mod.stage.bind(mod, record)
        record.update(digest=digest, assets=assets)
        active.append(record)

    before, after = effects.plan(current["active"]), effects.plan(active)
    index = stories.encode(active)
    maps = stages.prepare(tools, platform, active, current["active"])
    maps.extend(effects.files(after))
    from lunar_base.web import config  # noqa: PLC0415 - uses runtime-configured Lunar Base web config

    program = next((cache / row["assets"][row["cameraProgram"]] for row in active if row.get("cameraProgram")), None)
    maps.append((config.GAME_DB_PATH.parent / "camera-v1.wasm", program.read_bytes() if program else None))
    maps.append((config.GAME_DB_PATH.parent / game.FILE, game.encode(active, cache)))
    maps.extend(workshop.derived(active))
    maps.extend(workshop.signed_in(active))

    def publish():
        record = {"active": active, "settings": settings, "order": [m.id for m in choices]}
        stories.publish(tools, index, lambda: android_runtime.write_json(tools / SETTINGS, record), maps)

    patches = tables.operations(active)
    changed = patches != tables.operations(current["active"]) or effects.data_settings(before[0]) != effects.data_settings(after[0])
    if changed:
        token = effects.candidate.set(after)
        try:
            tables.rebuild(patches, publish)
        finally:
            effects.candidate.reset(token)
    else:
        publish()
    try:
        prune(cache, active)
    except OSError as exc:
        # The selection has already been committed. A cache lock must not
        # cause the Bunker guard to skip reloading the new master.
        LOGGER.warning("External Mods cache cleanup skipped: %s", exc)
    return changed


def prune(cache, active):
    """Delete cached assets no longer referenced by active mods or the bundle index."""
    # A loaded Windows DLL can stay locked until the next launch.
    keep = {asset for record in active for asset in record["assets"].values()}
    # The current process keeps using its original bundle selection until exit.
    index = cache.parent / "external-bundles.tsv"
    if index.is_file():
        keep.update(index.read_text(encoding="ascii", errors="replace").split())
    for path in cache.iterdir():
        if path.name not in keep and path.is_file():
            with contextlib.suppress(OSError):
                path.unlink()
