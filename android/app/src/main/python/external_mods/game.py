"""An import-free program and its fixed field-only resource allowlist."""
import struct
from typing import Literal

from pydantic.v1 import conlist, constr, root_validator

from .workshop import Model

FILE = "game-v1.bin"
Name = constr(strict=True, regex=r"[A-Za-z0-9_][A-Za-z0-9_ .()-]{0,62}\Z")


class Animation(Model):
    clip: Name
    state: Name | None = None  # absent means a one-shot


class Part(Model):
    source: Name
    target: Name
    mode: Literal["variant", "materials", "mesh"] = "variant"


class Costume(Model):
    parts: conlist(Part, min_items=1, max_items=8)


class GameProgram(Model):
    file: Name
    actor: Name | None = None
    animations: conlist(Animation, max_items=16) = []
    costumes: conlist(Costume, max_items=8) = []

    @root_validator(skip_on_failure=True)
    def validate_actor(cls, fields):
        if (fields["animations"] or fields["costumes"]) and not fields["actor"]:
            raise ValueError("Specify the field actor for animation and costume changes")
        for costume in fields["costumes"]:
            used = set()
            for part in costume.parts:
                if part.source in used or part.source == part.target or part.target in used:
                    raise ValueError("Use distinct costume part names")
                used.update((part.source, part.target))
        return fields


def encode(active, cache):
    for row in active:
        if not row.get("gameProgram"):
            continue
        spec = GameProgram(**row["gameProgram"])
        raw = (cache / row["assets"][spec.file]).read_bytes()
        if not 0 < len(raw) <= 512 * 1024:
            raise ValueError("Invalid game program size")
        name = lambda value: (value or "").encode("ascii")
        out = bytearray(struct.pack("<4s64sII", b"RGH1", name(spec.actor), len(spec.animations), len(spec.costumes)))
        for a in spec.animations:
            out += struct.pack("<64s64s", name(a.clip), name(a.state))
        for c in spec.costumes:
            out += struct.pack("<I", len(c.parts))
            for p in c.parts:
                out += struct.pack("<64s64sI", name(p.source), name(p.target),
                                   ("variant", "materials", "mesh").index(p.mode))
        return bytes(out) + raw
    return None
