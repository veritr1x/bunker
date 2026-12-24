"""Flatten enabled stories for the Unity player. No web content or mod-supplied paths."""

import struct

INDEX = "external-scenes.bin"


def encode(active):
    """Encode enabled story menus and scenes into the RCS binary index."""
    # Local scene keys may repeat between packs. Resolve to absolute slots now,
    # preserving load order and the author's choice order.
    menu, scenes, campaigns = [], [], []
    for mod in active:
        if not mod["menu"]:
            continue
        keys = {name: i for i, name in enumerate(mod["scenes"], len(scenes))}
        assets = mod["assets"]
        if mod.get("campaign"):
            campaigns.append((mod, keys))
        menu.extend(
            (entry["title"], entry["description"], keys[entry["scene"]], entry.get("slot", "both"), entry.get("direct", False))
            for entry in mod["menu"]
        )
        for scene in mod["scenes"].values():
            actor = mod["characters"].get(scene["speaker"], {})
            scenes.append(
                (
                    (
                        mod["name"],
                        actor.get("name", ""),
                        scene["text"],
                        assets.get(scene["image"], ""),
                        assets.get(actor.get("portrait"), ""),
                        assets.get(scene["music"], ""),
                    ),
                    [(label, keys[key]) for key, label in scene["choices"].items()],
                    scene.get("walk"),
                    keys,
                    assets,
                )
            )
    if not menu:
        return b""
    pictures = [(i, w, assets) for i, (_, _, w, _, assets) in enumerate(scenes) if w and w.get("picturebook")]
    extended = pictures or campaigns or any(slot != "both" or direct for *_, slot, direct in menu)
    articulated = (
        bool(pictures)
        or any(direct for *_, direct in menu)
        or any(
            p.get("parent") or p.get("frames") or any(p.get("pivot", ())) or p.get("texture")
            for mod, _ in campaigns
            for parts in mod["campaign"]["models"].values()
            for p in parts
        )
    )
    formulas = articulated or any(
        a.get("guard") or a.get("calc") or a.get("run") for mod, _ in campaigns for a in mod["campaign"]["actions"].values()
    )
    out = bytearray(b"RCS6" if pictures else b"RCS5" if articulated else b"RCS4" if formulas else b"RCS3" if extended else b"RCS2")

    def word(n):
        out.extend(struct.pack("<I", n))

    def text(value):
        raw = value.encode("utf-8")
        if len(raw) > 65535 or b"\0" in raw:
            raise ValueError("Invalid or oversized scene text")
        word(len(raw))
        out.extend(raw)
        if len(out) > 16 * 1024 * 1024:
            raise ValueError("Enabled stories exceed 16 MiB of text")

    def count(items):
        if len(items) > 65535:
            raise ValueError("Too many story entries")
        word(len(items))

    count(menu)
    for label, description, target, _, _ in menu:
        text(label)
        text(description)
        word(target)
    count(scenes)
    for fields, choices, walk, keys, assets in scenes:
        for value in fields:
            text(value)
        count(choices)
        for label, target in choices:
            text(label)
            word(target)
        word(int(bool(walk)))
        if walk:
            for key in ("deck", "actor", "near"):
                text(assets.get(walk[key], ""))
            for key in ("width", "spawn", "floor", "height", "frames"):
                word(walk[key])
            word(int(walk["guide"]))
            for point in walk["bounds"] or (40, walk["width"] - 40):
                word(point)
            count(walk["stops"])
            for stop in walk["stops"]:
                word(stop["x"])
                text(stop["label"])
                word(keys[stop["scene"]])
    if extended:
        from .scene_codec import extension  # noqa: PLC0415 - deferred: only needed for extended scene data

        if len(campaigns) > 256:
            raise ValueError("At most 256 active campaigns")
        extension(out, menu, campaigns, word, text, formulas, articulated)
    if pictures:
        from .manifest import Cue  # noqa: PLC0415 - deferred: avoids circular import during external_mods initialization

        count(pictures)
        defaults = Cue().dict()
        for index, walk, assets in pictures:
            p = walk["picturebook"]
            word(index)
            count(p["path"])
            for x, y in p["path"]:
                word(x)
                word(y)
            word(p["speed"])
            word(p["stride"])
            word(int(p["sequence"]))
            text(assets.get(p["marker"], ""))
            text(assets.get(p["frame"], ""))
            for stop in walk["stops"]:
                cue = stop["cue"] or defaults
                word(0 if cue["y"] is None else cue["y"] + 1)
                word(cue["radius"])
                word(cue["zoom"])
                word(int(cue["trigger"] == "enter"))
    if len(out) > 16 * 1024 * 1024:
        raise ValueError("Enabled stories exceed 16 MiB of text")
    return bytes(out)


def publish(tools, data, save, extra=()):
    """Swap the game index only after building the complete selection."""

    def write(path, value):
        if value is None:
            path.unlink(missing_ok=True)
        else:
            pending = path.with_suffix(".tmp")
            pending.write_bytes(value)
            pending.replace(path)

    undo = []
    try:
        for path, value in [(tools / INDEX, data or None), *extra]:
            before = path.read_bytes() if path.exists() else None
            if before == value:
                continue
            write(path, value)
            undo.append((path, before))
        save()
    except BaseException:
        for path, before in reversed(undo):
            write(path, before)
        raise
