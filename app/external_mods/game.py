"""An import-free program and its fixed field-only resource allowlist."""

import struct
from typing import Literal

from pydantic.v1 import Field, StrictBool, StrictStr, conlist, constr, root_validator

from .workshop import Model

FILE = "game-v1.bin"
# Overlay images, as host/fields/game_vm.h checks them again.
MAX_IMAGES, MAX_IMAGE_BYTES, MAX_IMAGE_TOTAL = 16, 256 * 1024, 1024 * 1024
MAX_IMAGE_SIDE, MAX_IMAGE_PIXELS = 512, 1024 * 1024
# The pack's own clip bundle for one player, as host/fields/game_vm.h checks it again.
CLIP_SECTION, MAX_CLIP_BUNDLE = b"RGHB", 16 * 1024 * 1024
Platform = Literal["windows", "linux", "android", "ios"]
Name = constr(strict=True, regex=r"[A-Za-z0-9_][A-Za-z0-9_ .()-]{0,62}\Z")


class Animation(Model):
    clip: Name
    state: Name | None = None  # absent means a one-shot
    pack: StrictBool = False  # load the clip from this player's clipBundle, not from the game's loaded assets


class Part(Model):
    source: Name
    target: Name
    mode: Literal["variant", "materials", "mesh"] = "variant"


class Costume(Model):
    parts: conlist(Part, min_items=1, max_items=8)


class GameProgram(Model):
    file: Name
    abi: Literal[1, 2, 3] = 1  # 2: the RGH2 frame with speed and images. 3: RGH3, which adds the whole controller
    actor: Name | None = None
    animations: conlist(Animation, max_items=64) = Field(default_factory=list)
    costumes: conlist(Costume, max_items=8) = Field(default_factory=list)
    images: conlist(Name, max_items=MAX_IMAGES) = Field(default_factory=list)
    # One UnityFS bundle per player holding the clips marked "pack". Manifest.resolve keeps only the selected player's.
    clipBundle: dict[Platform, StrictStr] = Field(default_factory=dict)  # noqa: N815 - manifest schema field

    @root_validator(skip_on_failure=True)
    def validate_actor(cls, fields):  # noqa: N805 - Pydantic v1 root validator receives the model class
        if fields["images"] and fields["abi"] == 1:
            raise ValueError('Overlay images need "abi": 2 or 3')
        if len(set(fields["images"])) != len(fields["images"]):
            raise ValueError("Use distinct overlay image names")
        if fields["clipBundle"] and not any(a.pack for a in fields["animations"]):
            raise ValueError('A clipBundle needs an animation with "pack": true')
        if (fields["animations"] or fields["costumes"]) and not fields["actor"]:
            raise ValueError("Specify the field actor for animation and costume changes")
        for costume in fields["costumes"]:
            used = set()
            for part in costume.parts:
                if part.source in used or part.source == part.target or part.target in used:
                    raise ValueError("Use distinct costume part names")
                used.update((part.source, part.target))
        return fields


def images(files):
    """Check (name, bytes) PNG overlay images against the player's limits."""
    total = pixels = 0
    for name, data in files:
        if not 33 <= len(data) <= MAX_IMAGE_BYTES or data[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR":
            raise ValueError(f"{name} must be a PNG of at most {MAX_IMAGE_BYTES // 1024} KiB")
        w, h = struct.unpack(">II", data[16:24])
        if not (0 < w <= MAX_IMAGE_SIDE and 0 < h <= MAX_IMAGE_SIDE):
            raise ValueError(f"{name} needs an image of at most {MAX_IMAGE_SIDE} by {MAX_IMAGE_SIDE}")
        total += len(data)
        pixels += w * h
    if total > MAX_IMAGE_TOTAL or pixels > MAX_IMAGE_PIXELS:
        raise ValueError("Overlay images exceed 1 MiB or one megapixel together")


def encode(active, cache):
    """Encode the active mod's game program and referenced resource into its binary format."""
    for row in active:
        if not row.get("gameProgram"):
            continue
        spec = GameProgram(**row["gameProgram"])
        raw = (cache / row["assets"][spec.file]).read_bytes()
        if not 0 < len(raw) <= 512 * 1024:
            raise ValueError("Invalid game program size")
        name = lambda value: (value or "").encode("ascii")
        # Each abi has its own tag, so older packs run unchanged on older players.
        tag = b"RGH%d" % spec.abi
        out = bytearray(struct.pack("<4s64sII", tag, name(spec.actor), len(spec.animations), len(spec.costumes)))
        for a in spec.animations:
            out += struct.pack("<64s64s", name(a.clip), name(a.state))
        for c in spec.costumes:
            out += struct.pack("<I", len(c.parts))
            for p in c.parts:
                out += struct.pack("<64s64sI", name(p.source), name(p.target), ("variant", "materials", "mesh").index(p.mode))
        if spec.abi > 1:
            files = [(image, (cache / row["assets"][image]).read_bytes()) for image in spec.images]
            images(files)
            out += struct.pack("<I", len(files))
            for _, data in files:
                out += struct.pack("<I", len(data)) + data
        packed = [a.pack for a in spec.animations]
        if any(packed):
            # One flag per clip, then this player's bundle. A player without one gets
            # an empty bundle and reports those clips as unavailable.
            if len(spec.clipBundle) > 1:
                raise ValueError("Resolve the game program for one player")
            data = b"".join((cache / row["assets"][path]).read_bytes() for path in spec.clipBundle.values())
            if len(data) > MAX_CLIP_BUNDLE or (data and not data.startswith(b"UnityFS\0")):
                raise ValueError(f"The clip bundle must be UnityFS of at most {MAX_CLIP_BUNDLE >> 20} MiB")
            out += CLIP_SECTION + bytes(packed) + struct.pack("<I", len(data)) + data
        return bytes(out) + raw
    return None
