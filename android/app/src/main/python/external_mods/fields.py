"""Portable 3D scene descriptors and static checks. Import never runs the program."""

import hashlib
import mmap
import re
import struct
import zlib
from pathlib import Path
from typing import Literal

from pydantic.v1 import Field, StrictBool, StrictStr, conint, constr

from .workshop import Id, Label, Model

Number = conint(strict=True, ge=1, le=2**31 - 1)
Resource = constr(strict=True, regex=r"^[A-Za-z0-9_][A-Za-z0-9_. /-]{0,62}\Z")
Phones = dict[Literal["android", "ios"], StrictStr]


class Actor(Model):
    side: Literal["ally", "enemy"]
    model: constr(strict=True, regex=r"^ch[0-9]{6}\Z")
    portrait: Resource | None = None


class Scene(Model):
    id: Number
    environment: constr(strict=True, regex=r"^[a-z]{2}[0-9]{6}\Z")
    battle: StrictBool = False
    actors: list[Actor] = Field(default_factory=list)


class Legacy(Model):
    # The manager can still identify and back up a previously installed
    # desktop plugin / phone registry entry during a reviewed upgrade.
    runtime: Id
    file: StrictStr
    maps: Phones


class Stage(Model):
    runtime: Literal["field-v1"]
    file: StrictStr
    maps: Phones
    program: StrictStr
    chapter: Number
    quest: Number
    subtitle: Label
    banner: Resource
    settings: list[Id] = Field(default_factory=list)
    scenes: list[Scene]

    def check(self, mod):
        if mod.native or mod.bundles:
            raise ValueError("A portable field cannot require native plugins or bundle overrides")
        for text in (mod.name, self.subtitle):
            if any(ord(c) < 32 or c in "<>" for c in text):
                raise ValueError("Use plain text for the chapter and quest names")
        if len(set(self.settings)) != len(self.settings) or len(self.settings) > 32:
            raise ValueError("Specify at most 32 distinct field options")
        for key in self.settings:
            if key not in mod.options or mod.options[key].type not in {"toggle", "slider", "select"}:
                raise ValueError(f"Unsupported field option {key}")
        if not 1 <= len(self.scenes) <= 64 or len({s.id for s in self.scenes}) != len(self.scenes):
            raise ValueError("Use 1 to 64 distinct field scenes")
        for scene in self.scenes:
            if scene.actors and (not scene.battle or len({a.side for a in scene.actors}) != len(scene.actors)):
                raise ValueError("Specify each side at most once in a native battle")

    def bind(self, mod, record):
        # Only intercept scenes inserted by this pack. A chapter must own
        # its quest and the game must continue to own every battle.
        def rows(table):
            return [p["insert"] for p in record["patches"] if p["table"] == table and p.get("insert")]

        groups = {
            r["EventQuestSequenceGroupId"]
            for r in rows("m_event_quest_chapter")
            if r.get("EventQuestChapterId") == self.chapter and r.get("EventQuestSequenceGroupId")
        }
        if not groups:
            raise ValueError("The field must insert its own chapter")
        sequences = {
            r["EventQuestSequenceId"]
            for r in rows("m_event_quest_sequence_group")
            if r.get("EventQuestSequenceGroupId") in groups and r.get("EventQuestSequenceId")
        }
        if not any(r.get("QuestId") == self.quest for r in rows("m_quest")):
            raise ValueError("The field must insert its own quest")
        if not any(r.get("EventQuestSequenceId") in sequences and r.get("QuestId") == self.quest for r in rows("m_event_quest_sequence")):
            raise ValueError("Link the field's own chapter to its quest through a sequence group and sequence")
        scenes = {r["QuestSceneId"]: r for r in rows("m_quest_scene") if "QuestSceneId" in r}
        battles = {r["QuestSceneId"] for r in rows("m_quest_scene_battle") if "QuestSceneId" in r and r.get("BattleGroupId")}
        for scene in self.scenes:
            r = scenes.get(scene.id, {})
            if r.get("QuestId") != self.quest or r.get("QuestSceneType") != (3 if scene.battle else 4):
                raise ValueError(f"Field scene {scene.id} needs its own matching quest scene")
            if scene.battle and scene.id not in battles:
                raise ValueError(f"Field scene {scene.id} needs its own native battle row")
        values = record["values"]
        bound = self.dict()
        bound["inputs"] = [
            list(mod.options[k].choices).index(values[k]) if mod.options[k].type == "select" else int(values[k]) for k in self.settings
        ]
        record["stage"] = bound


class Reader:
    def __init__(self, data):
        self.data, self.pos = data, 0

    def skip(self, n):
        self.pos += n
        if self.pos > len(self.data):
            raise ValueError("Truncated field data")

    def take(self, n):
        self.skip(n)
        return self.data[self.pos - n : self.pos]

    def text(self, optional=False):
        data = self.take(self.number(0 if optional else 1, 63))
        if any(c < 32 or c == 127 for c in data):
            raise ValueError("Invalid field asset label")
        return data.decode("utf8")

    def finish(self, label):
        if self.pos != len(self.data):
            raise ValueError(f"Extra data in field {label}")

    def number(self, low=0, high=0xFFFFFFFF):
        value = struct.unpack("<I", self.take(4))[0]
        if not low <= value <= high:
            raise ValueError("Invalid field resource size or index")
        return value

    def leb(self):
        n = 0
        for shift in range(0, 35, 7):
            b = self.take(1)[0]
            n |= (b & 127) << shift
            if b < 128 and n < 2**32:
                return n
        raise ValueError("Invalid field program integer")


def program(data):
    """Check the portable ABI up front. Wasmi validates instructions before execution."""
    r = Reader(data)
    if len(data) > 512 * 1024 or r.take(8) != b"\0asm\x01\0\0\0":
        raise ValueError("Use a WebAssembly v1 field program up to 512 KiB")
    # DataCount precedes Code even though its section number is higher.
    order = (1, 2, 3, 4, 5, 6, 7, 8, 9, 12, 10, 11)
    sections, previous = {}, -1
    while r.pos < len(data):
        tag = r.take(1)[0]
        section = r.take(r.leb())
        if tag:
            if tag not in order or order.index(tag) <= previous:
                raise ValueError("Unexpected program section")
            previous = order.index(tag)
            sections[tag] = Reader(section)
    if 8 in sections or (2 in sections and sections[2].leb()):
        raise ValueError("Field programs cannot have imports or a start function")
    if not {1, 3, 5, 7, 10}.issubset(sections):
        raise ValueError("Missing field program section")
    memory = sections[5]
    if memory.leb() != 1 or memory.leb() != 1 or not 1 <= memory.leb() <= memory.leb() <= 256:
        raise ValueError("Declare one bounded field memory up to 16 MiB")
    memory.finish("memory declaration")
    if 2 in sections:
        sections[2].finish("imports")
    exports = sections[7]
    if exports.leb() != 2:
        raise ValueError("Export only field and memory")
    names = {}
    for _ in range(2):
        name = exports.take(exports.leb())
        names[name] = exports.take(1)[0], exports.leb()
    if names.get(b"memory") != (2, 0) or names.get(b"field", (-1,))[0] != 0:
        raise ValueError("Invalid field program exports")
    exports.finish("exports")
    functions, types, code = sections[3], sections[1], sections[10]
    target = names[b"field"][1]
    count, signatures = functions.leb(), types.leb()
    if target >= count or code.leb() != count:
        raise ValueError("Missing field function or mismatched code count")
    for index in range(count):
        signature = functions.leb()
        if signature >= signatures:
            raise ValueError("Missing field function type")
        if index == target:
            entry = signature
        body = code.take(code.leb())
        if len(body) < 2 or body[-1] != 0x0B:
            raise ValueError("Incomplete field function body")
    code.finish("code")
    functions.finish("function declarations")
    for index in range(signatures):
        if types.take(1) != b"\x60":
            raise ValueError("Use numeric WebAssembly function types")
        params, returns = types.take(types.leb()), types.take(types.leb())
        if any(t not in (0x7C, 0x7D, 0x7E, 0x7F) for t in params + returns):
            raise ValueError("Use numeric WebAssembly function types")
        if index == entry and (params != b"\x7f" or returns != b"\x7f"):
            raise ValueError("The field function must take and return one i32")
    types.finish("function types")


def image(data, key):
    """Verify PNG framing and checksums without decoding pixels in the manager."""
    if not 33 <= len(data) <= 16 * 1024 * 1024 or data[:16] != b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR":
        raise ValueError(f"Invalid image {key}")
    w, h = struct.unpack_from(">II", data, 16)
    if not 1 <= min(w, h) <= max(w, h) <= 4096:
        raise ValueError(f"Invalid field image size for {key}")
    pos, encoded = 8, False
    while pos + 12 <= len(data):
        length = struct.unpack_from(">I", data, pos)[0]
        tag = data[pos + 4 : pos + 8]
        end = pos + 8 + length
        if end + 4 > len(data) or zlib.crc32(data[pos + 4 : end]) != struct.unpack_from(">I", data, end)[0]:
            raise ValueError(f"Damaged image {key}")
        if tag == b"IDAT" and length:
            encoded = True
        if tag == b"IEND":
            if encoded and not length and end + 4 == len(data):
                return w * h
            break
        pos = end + 4
    raise ValueError(f"Incomplete image {key}")


def geometry(r, rig, images):
    """Bound all lengths before publication. Unity's adapter checks individual vertices and poses."""
    start, bones = r.pos, 0
    if rig:
        bones, surfaces, clips = r.number(1, 256), r.number(1, 256), r.number(0, 64)
        for joint in range(bones):
            r.skip(4)
            parent = r.number()
            if parent != 0xFFFFFFFF and parent >= joint:
                raise ValueError("Invalid field joint hierarchy")
        r.skip(bones * 64)
        for _ in range(clips):
            r.text()
            r.skip(r.number(2, 4096) * bones * 28)
    else:
        surfaces = r.number(1, 512)
    bank = r.pos - start if rig else 0
    vertices = 0
    for _ in range(surfaces):
        r.text()
        texture = r.text(optional=True)
        if texture:
            images.add(texture)
        n, indices, flags = r.number(1, 65535), r.number(3, 786432), r.number(0, 31)
        if indices % 3 or bool(flags & 1) != rig:
            raise ValueError("Invalid triangles or weights on a field surface")
        vertices += n
        if vertices > 1_000_000:
            raise ValueError("Too many vertices in one field resource")
        r.skip(36 * n + 4 * indices + (8 * n if rig else 0))
    return bank


def archive(path: Path, stage, platform, shader):
    """Validate a portable field archive against its stage declaration and resource limits."""
    if path.stat().st_size < 4 or path.stat().st_size > 128 * 1024 * 1024:
        raise ValueError("Use a field archive up to 128 MiB")
    with path.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
        r = Reader(data)
        if r.take(4) != b"RFS1":
            raise ValueError("Unknown field archive version")
        resources, pixels, pcm, models, bank, clips = {}, 0, 0, 0, 0, 0
        images = {stage.banner, *(a.portrait for s in stage.scenes for a in s.actors if a.portrait)}
        while r.pos < len(data):
            size = r.number()
            if not 1 <= size <= 63 or len(resources) >= 4096:
                raise ValueError("Too many field assets or invalid name length")
            key = r.take(size).decode("ascii")
            if key in resources or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_. /-]*", key):
                raise ValueError("Duplicate or invalid field asset name")
            kind, length = r.number(), r.number()
            if not 1 <= kind <= 6 or not length or r.pos + length > len(data):
                raise ValueError(f"Invalid field asset {key}")
            resources[key] = kind
            end = r.pos + length
            if kind == 1:
                if length > 16 * 1024 * 1024:
                    raise ValueError(f"Oversized image {key}")
                pixels += image(data[r.pos : end], key)
                if pixels > 48 * 1024 * 1024:
                    raise ValueError("Field image budget exceeded")
            elif kind in (2, 3):
                clips += 1
                pcm += length * (1 if kind == 2 else 4)
                if (
                    not re.fullmatch(r"audio/[A-Za-z0-9_-]{1,48}", key)
                    or length % 2
                    or length > 16 * 1024 * 1024
                    or pcm > 48 * 1024 * 1024
                    or clips > 128
                ):
                    raise ValueError(f"Invalid or oversized audio {key}")
            elif kind in (4, 5):
                models += int(kind == 5)
                bank += geometry(r, kind == 5, images)
                if r.pos != end:
                    raise ValueError(f"Incorrect geometry length for {key}")
                if models > 12 or bank > 12 * 1024 * 1024:
                    raise ValueError("Use at most twelve field models with 12 MiB of motion data")
            elif (
                kind == 6
                and key == "material/" + platform
                and (length > 1024 * 1024 or hashlib.sha256(data[r.pos : r.pos + length]).hexdigest() != shader)
            ):
                raise ValueError("Use the shared, unmodified field material for this player")
            r.pos = end
        for key in sorted(images):
            if resources.get(key) != 1:
                raise ValueError(f"Missing field image {key}")
        if resources.get("material/" + platform) != 6:
            raise ValueError("Missing field material for this player")
