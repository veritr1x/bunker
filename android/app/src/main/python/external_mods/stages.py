"""Publish content-addressed field programs and the shared idle Unity map."""

import hashlib
import json
import mmap
import re
import struct
import tempfile
from pathlib import Path

from octo_cache import fields as octo_fields

from . import bundles as bundle_format
from . import fields
from .manifest import MOBILE

INDEX = "external-fields.bin"
LEGACY = "external-stages.tsv"


def templates():
    """Load the engine-generated field material and idle map templates."""
    # Engine-generated material and idle map only. No story, scene IDs,
    # author names, stage digests or program digests are compiled in.
    return json.loads(Path(__file__).with_name("field-assets.json").read_bytes())


def verify(mod, platform, selected, folder, cache):
    """Validate a stage's map, program and archive against the pack and platform."""
    stage = mod.stage
    base = templates()[platform]

    def source(name):
        return cache / selected[name] if cache is not None else folder / name

    if platform in MOBILE and selected[stage.maps[platform]] != base["room"]["sha256"] + ".map":
        raise ValueError("Use the unmodified empty event map for this player")
    with source(stage.program).open("rb") as f:
        fields.program(f.read(512 * 1024 + 1))
    fields.archive(source(stage.file), stage, platform, base["shader"])
    stage.bind(mod, mod.resolve(mod.settings({}), platform))


def index(packs):
    """Little-endian RFI1, decoded by host/fields/index.h."""
    data = bytearray(b"RFI1")

    def number(n):
        data.extend(struct.pack("<I", n & 0xFFFFFFFF))

    def text(s):
        value = s.encode("utf-8")
        number(len(value))
        data.extend(value)

    if len(packs) > 32:
        raise ValueError("Enable at most 32 field packs")
    number(len(packs))
    chapters, quests, scenes = set(), set(), set()
    for mod in packs:
        stage = mod["stage"]
        if stage["chapter"] in chapters or stage["quest"] in quests:
            raise ValueError("Two fields use the same chapter or quest")
        chapters.add(stage["chapter"])
        quests.add(stage["quest"])
        text(mod["id"])
        number(stage["chapter"])
        number(stage["quest"])
        text(mod["name"])
        text(stage["subtitle"])
        text(stage["banner"])
        text(mod["assets"][stage["file"]])
        text(mod["assets"][stage["program"]])
        number(len(stage["inputs"]))
        for value in stage["inputs"]:
            number(value)
        number(len(stage["scenes"]))
        for scene in stage["scenes"]:
            if scene["id"] in scenes:
                raise ValueError("Two fields use the same quest scene")
            scenes.add(scene["id"])
            number(scene["id"])
            text(scene["environment"])
            number(scene["battle"])
            number(len(scene["actors"]))
            for actor in scene["actors"]:
                number(int(actor["side"] == "enemy"))
                text(actor["model"])
                text(actor["portrait"] or "")
    return bytes(data)


def game_objects(list_path, expected):
    # Use the phone's own object IDs. Android and iOS catalogs differ.
    """Read the object ids and resource names for the expected scene slots."""
    wanted, found = {p.encode() for p in expected}, {}
    with list_path.open("rb") as src, mmap.mmap(src.fileno(), 0, access=mmap.ACCESS_READ) as listing:
        digest = hashlib.md5(listing, usedforsecurity=False).hexdigest()
        for kind, row in octo_fields(listing):
            if kind != 2 or not any(name in row for name in wanted):
                continue
            values = dict(octo_fields(row))
            name = values.get(3)
            if name in wanted and re.fullmatch(rb"[a-zA-Z0-9_-]{1,64}", values.get(11, b"")):
                found[name.decode()] = values[11].decode("ascii")
                wanted.discard(name)
                if not wanted:
                    break
    return digest, found


def game_object(list_path, expected):
    """Read one required scene slot from the phone's object list."""
    digest, found = game_objects(list_path, [expected])
    if expected not in found:
        raise ValueError(f"The game files lack the required scene slot {expected}.")
    return digest, found[expected]


def install_room(root, listing, platform, room, cache):
    """Use Bunker's normal, versioned asset service. Never modify the resource dump."""
    digest, key = game_object(listing, room["path"])
    data = (cache / (room["sha256"] + ".map")).read_bytes()
    if hashlib.sha256(data).hexdigest() != room["sha256"]:
        raise ValueError("The event map changed during installation.")
    slot = "scene-" + hashlib.sha256((digest + room["sha256"]).encode()).hexdigest()[:32]
    target = root / (slot + "." + platform)
    row = {"path": room["path"], "size": len(data), "crc": room["crc"], "md5": hashlib.md5(data, usedforsecurity=False).hexdigest()}
    pack = {
        "format": 1,
        "id": slot,
        "platform": platform,
        "name": "Event map",
        "version": "1",
        "list_md5": digest,
        "scale": 1,
        "bundles": {key: row},
    }
    name = Path("bundles") / (key + ".assetbundle")
    if target.exists():
        if json.loads((target / "pack.json").read_bytes()) != pack or (target / name).read_bytes() != data:
            raise ValueError("A cached event map is incomplete.")
        return slot
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        folder = Path(tmp) / "pack"
        (folder / name).parent.mkdir(parents=True)
        (folder / name).write_bytes(data)
        (folder / "pack.json").write_text(json.dumps(pack), encoding="utf-8")
        folder.rename(target)
    return slot


def prepare(tools, platform, active, previous):
    """The one writer of external-mod-scenes/<platform>/enabled.json: field rooms, then bundle replacements."""
    fielded = any(m.get("stage") for m in active + previous)
    replaced = platform in MOBILE and any(m.get("bundles") for m in active + previous)
    if not (fielded or replaced):
        return []
    packs = [m for m in active if m.get("stage")]
    changes = [(tools / INDEX, index(packs) if packs else None)] if fielded else []
    if platform not in MOBILE:
        return changes
    from lunar_base.web import config  # noqa: PLC0415 - deferred Lunar Base config import for mobile prep

    root = config.ASSETS_DIR.parent / "external-mod-scenes" / platform
    root.mkdir(parents=True, exist_ok=True)
    listing = config.REVISIONS_DIR / "0" / platform / "list.bin"
    if not listing.is_file():
        listing = config.REVISIONS_DIR / "0" / "list.bin"
    rooms = []
    if packs:
        if config.find_master_data_bin().name != "20240404193219.bin.e":
            raise ValueError("These scenes require the Global 3.7.1 player.")
        # The same idle map is shared by all enabled story packs. A pack
        # cannot nominate a different resource dump path or supply a timeline.
        rooms.append(install_room(root, listing, platform, templates()[platform]["room"], tools / "external-files"))
    replacing = [m for m in active if m.get("bundles")]
    if replacing:
        digest, objects = game_objects(listing, {p for m in replacing for p in m["bundles"]})
        for mod in replacing:
            missing = sorted(mod["bundles"].keys() - objects.keys())
            if missing:
                raise ValueError(f"{mod['name']} replaces {missing[0]}, which these game files lack.")
            # Later packs apply over earlier ones, as Bunker orders enabled texture packs.
            rooms.append(bundle_format.install(root, platform, digest, objects, mod, tools / "external-files"))
    changes.append((root / "enabled.json", json.dumps({"format": 1, "enabled": rooms}).encode()))
    if fielded and (tools / LEGACY).exists():
        changes.append((tools / LEGACY, None))
    return changes
