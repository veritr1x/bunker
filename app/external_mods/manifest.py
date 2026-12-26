"""Version 1 data packs. A manifest never supplies HTML, script or a host path."""

import re
import sys
from typing import Literal, get_args

from pydantic.v1 import Field, StrictBool, StrictFloat, StrictInt, StrictStr, conint, constr, root_validator, validator

from . import bundles as bundle_format
from . import effects
from . import encounters as chapter_format
from . import fields as field_format
from .game import GameProgram
from .workshop import Campaign, Id, Label, Level, Model, Tactic, Technique, Text, Timer, Widget

Scalar = StrictBool | StrictInt | StrictStr
Platform = Literal["windows", "linux", "android", "ios"]
PLATFORMS = get_args(Platform)
MOBILE = ("android", "ios")
# Android's embedded CPython 3.11 can report "linux". The mobile launchers
# also pass their platform explicitly, including on the iOS simulator.
PLATFORM = "android" if hasattr(sys, "getandroidapilevel") else "windows" if sys.platform == "win32" else sys.platform
IMAGE = (".png", ".jpg", ".jpeg")
AUDIO = (".mp3", ".wav", ".ogg")


def filename(path, types):
    """Validate a pack asset filename against the allowed characters and extensions."""
    if (
        not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,119}", path)
        or not path.lower().endswith(types)
        or re.fullmatch(r"(?i)con|prn|aux|nul|com[0-9]|lpt[0-9]", path.split(".")[0])
    ):
        raise ValueError(f"Invalid asset filename {path}")
    return path


class Option(Model):
    label: Label
    help: Text = ""
    type: Literal["toggle", "slider", "select", "text", "costume"]
    default: Scalar
    min: StrictInt = 0
    max: StrictInt = 100
    step: StrictInt = 1
    choices: dict[Id, Label] = Field(default_factory=dict)

    def check(self, value):
        if self.type == "toggle":
            ok = type(value) is bool
        elif self.type == "slider":
            ok = (
                type(value) is int
                and -(2**31) <= self.min <= value <= self.max < 2**31
                and self.step > 0
                and (value - self.min) % self.step == 0
            )
        elif self.type == "select":
            ok = isinstance(value, str) and value in self.choices
        elif self.type == "costume":
            ok = effects.costume(value)
        else:
            ok = isinstance(value, str) and len(value) <= 200 and not re.search(r"[\x00-\x1f]", value)
        if not ok:
            raise ValueError(f"Invalid setting for {self.label}")
        return value


class Character(Model):
    name: Label
    portrait: str = ""


class Cue(Model):
    y: conint(strict=True, ge=0, le=720) | None = None
    radius: conint(strict=True, ge=16, le=320) = 100
    zoom: conint(strict=True, ge=100, le=150) = 110
    trigger: Literal["tap", "enter"] = "tap"


class Picturebook(Model):
    path: list[tuple[StrictInt, StrictInt]]
    speed: conint(strict=True, ge=40, le=800) = 280
    stride: conint(strict=True, ge=8, le=640) = 128
    sequence: StrictBool = True
    marker: StrictStr = ""
    frame: StrictStr = ""

    def limits(self, walk):
        if not 2 <= len(self.path) <= 256:
            raise ValueError("A picturebook path needs 2 to 256 points")
        last = 39
        for x, y in self.path:
            if not last < x <= walk.width - 40 or not 0 <= y <= 720:
                raise ValueError("Picturebook path must run left to right inside the deck")
            last = x
        bounds = self.path[0][0], self.path[-1][0]
        if walk.bounds and walk.bounds != bounds:
            raise ValueError("Picturebook bounds must match the path endpoints")
        if walk.deck.lower().endswith(".field"):
            raise ValueError("Picturebooks use a 2D deck and sprite sheet")
        return bounds


class Stop(Model):
    x: StrictInt
    label: Label
    scene: Id
    cue: Cue | None = None


class Walk(Model):
    deck: Label
    actor: Label
    near: str = ""
    guide: Id | None = None
    width: conint(strict=True, ge=1280, le=16384)
    bounds: tuple[StrictInt, StrictInt] | None = None
    spawn: StrictInt
    floor: conint(strict=True, ge=120, le=710) = 550
    height: conint(strict=True, ge=24, le=480) = 156
    frames: conint(strict=True, ge=1, le=64) = 1
    stops: list[Stop]
    picturebook: Picturebook | None = None


class Scene(Model):
    text: Text
    speaker: Id | None = None
    image: str = ""
    music: str = ""
    walk: Walk | None = None
    choices: dict[Id, Label] = Field(default_factory=dict)
    level: Level | None = None
    layout: Literal["story", "custom"] = "story"
    widgets: list[Widget] = Field(default_factory=list)
    timers: list[Timer] = Field(default_factory=list)


class Menu(Model):
    title: Label
    description: Text = ""
    scene: Id
    when: Id | None = None
    slot: Literal["both", "subquests", "menu"] = "both"
    direct: StrictBool = False


class Reference(Model):
    option: Id


class Setting(Reference):
    choices: dict[Id, StrictBool | StrictInt | StrictFloat] | None = None


Number = StrictInt | StrictFloat
Value = StrictBool | Number | Setting


class Range(Model):
    min: StrictInt | None = None
    max: StrictInt | None = None

    @root_validator(skip_on_failure=True)
    def ordered(cls, fields):  # noqa: N805 - Pydantic v1 root validator receives the model class
        lo, hi = fields["min"], fields["max"]
        if (lo is None and hi is None) or (lo is not None and hi is not None and lo > hi):
            raise ValueError("Specify an inclusive min or max in ascending order")
        return fields


class Scale(Model):
    by: StrictInt | Reference
    divide: conint(strict=True, ge=1, le=2147483647) = 1
    rounding: Literal["down", "up", "nearest"] = "down"


class Challenge(Model):
    event: Literal["challenge"]
    multiplier: StrictInt | Setting
    when: Id | None = None


class Grant(Model):
    event: Literal["grant"]
    item: conint(strict=True, ge=1, le=2147483647)
    to: Literal["gold", "gems"]
    amount: StrictInt | Setting
    when: Id | None = None


class Patch(Model):
    table: constr(strict=True, regex=r"^m_[a-z0-9_]{1,128}\Z")
    match: dict[str, Scalar | StrictFloat | Range] = Field(default_factory=dict)
    set: dict[str, Scalar | StrictFloat | Reference] = Field(default_factory=dict)
    scale: dict[str, Scale] = Field(default_factory=dict)
    insert: dict[str, Scalar | StrictFloat | Reference] = Field(default_factory=dict)
    clone: StrictBool = False
    when: Id | None = None
    platforms: list[Platform] | None = None

    @root_validator(skip_on_failure=True)
    def operation(cls, fields):  # noqa: N805 - Pydantic v1 root validator receives the model class
        if fields["platforms"] == []:
            raise ValueError("A targeted patch needs at least one player")
        if fields["insert"]:
            if fields["match"] or fields["set"] or fields["scale"] or fields["clone"]:
                raise ValueError("Use insert alone")
        elif not fields["match"] or not (fields["set"] or fields["scale"]):
            raise ValueError("Supply match and either set or scale")
        if fields["scale"].keys() & fields["set"].keys():
            raise ValueError("A column cannot be scaled and set in the same edit")
        return fields


class Manifest(Model):
    api: Literal[1]
    id: Id
    name: Label
    version: Label
    author: Label
    description: Text = ""
    requires: list[Id] = Field(default_factory=list)
    conflicts: list[Id] = Field(default_factory=list)
    options: dict[Id, Option] = Field(default_factory=dict)
    characters: dict[Id, Character] = Field(default_factory=dict)
    scenes: dict[Id, Scene] = Field(default_factory=dict)
    menu: list[Menu] = Field(default_factory=list)
    patches: list[Patch] = Field(default_factory=list)
    effects: dict[StrictStr, Value | dict[StrictStr, Value]] = Field(default_factory=dict)
    rules: list[Challenge | Grant] = Field(default_factory=list)
    camera: dict[StrictStr, Value] = Field(default_factory=dict)
    cameraProgram: StrictStr | None = None  # noqa: N815 - manifest schema field
    gameProgram: GameProgram | None = None  # noqa: N815 - manifest schema field
    campaign: Campaign | None = None
    encounters: chapter_format.Chapter | None = None
    battleAI: list[Tactic] = Field(default_factory=list)  # noqa: N815 - manifest schema field
    techniques: list[Technique] = Field(default_factory=list)
    stage: field_format.Stage | field_format.Legacy | None = None
    variants: dict[Platform, dict[StrictStr, StrictStr]] = Field(default_factory=dict)
    native: dict[Literal["windows", "linux"], str] = Field(default_factory=dict)
    # Desktop keys are converted source bundle digests. Phone keys are the game's asset paths.
    bundles: dict[Platform, dict[StrictStr, Label]] = Field(default_factory=dict)

    @root_validator(pre=True)
    def link_encounters(cls, fields):  # noqa: N805 - Pydantic v1 root validator receives the model class
        return chapter_format.link(fields)

    @validator("bundles")
    def bundle_keys(cls, value):  # noqa: N805 - Pydantic v1 validator receives the model class
        for target, bundles in value.items():
            for key in bundles:
                if target in MOBILE:
                    bundle_format.asset_path(key)
                elif not re.fullmatch(r"[a-f0-9]{64}", key):
                    raise ValueError(f"Invalid source bundle digest {key}")
        return value

    def resources(self, platform=PLATFORM):
        """Map logical names to files in the ZIP, including this player's media variants."""
        if platform not in PLATFORMS:
            raise ValueError(f"Unknown player platform {platform}")
        if self.stage and platform in MOBILE and platform not in self.stage.maps:
            raise ValueError(f"No scene data for {platform}")
        if isinstance(self.stage, field_format.Stage):
            self.stage.check(self)
        elif self.stage:
            if self.stage.runtime == "field-v1" or not self.native:
                raise ValueError("Incomplete portable field descriptor")
            if platform not in MOBILE and platform not in self.native:
                raise ValueError(f"No native scene plugin for {platform}")
        if self.native and platform not in self.native and not (self.stage and platform in MOBILE):
            raise ValueError(f"{self.name} needs a native plugin for {', '.join(self.native)}. It cannot run on {platform}.")
        if self.bundles and not self.bundles.get(platform):
            raise ValueError(f"No replacement bundles for {platform}")
        if not (
            self.menu
            or self.stage
            or self.native
            or self.bundles.get(platform)
            or self.effects
            or self.rules
            or self.camera
            or self.gameProgram
            or self.battleAI
            or self.techniques
            or any(not p.platforms or platform in p.platforms for p in self.patches)
        ):
            raise ValueError("Supply a menu, patches, effects, rules, camera, tactics, techniques, bundles or plugin")
        if self.id in self.requires + self.conflicts:
            raise ValueError("A mod cannot depend on or conflict with itself")
        for option in self.options.values():
            option.check(option.default)
        for entry in self.menu + self.patches + self.rules:
            if entry.when and (entry.when not in self.options or self.options[entry.when].type != "toggle"):
                raise ValueError(f"Unknown toggle {entry.when}")
        for patch in self.patches:
            for scale in patch.scale.values():
                effects.validate_scale(scale.by, self.options)
            for value in (patch.set or patch.insert).values():
                if isinstance(value, Reference) and value.option not in self.options:
                    raise ValueError(f"Unknown option {value.option}")
        targets = {m.scene for m in self.menu}
        media = {}

        def add(path, types):
            if path:
                media[filename(path, types)] = types

        if len(self.battleAI) > 64:
            raise ValueError("A battle policy can have at most 64 tactics")
        for rule in self.battleAI:
            rule.check(self.options)
        if len(self.techniques) > 96:
            raise ValueError("At most 96 battle techniques per pack")
        used = set()
        for move in self.techniques:
            move.check(self.options)
            if (move.quest, move.slot) in used:
                raise ValueError(f"Duplicate technique slot {move.slot}")
            used.add((move.quest, move.slot))
        effects.resolve(self, self.settings({}), validate=True)
        if self.campaign:
            self.campaign.check(self, lambda name: add(name, IMAGE))
        elif any(s.level or s.widgets or s.timers or s.layout != "story" for s in self.scenes.values()):
            raise ValueError("Levels, widgets, timers and custom layouts require a campaign")
        for character in self.characters.values():
            add(character.portrait, IMAGE)
        for scene in self.scenes.values():
            if scene.speaker and scene.speaker not in self.characters:
                raise ValueError(f"Unknown character {scene.speaker}")
            targets.update(scene.choices)
            add(scene.image, IMAGE)
            add(scene.music, AUDIO)
            walk = scene.walk
            if walk:
                if scene.choices or not 1 <= len(walk.stops) <= 64:
                    raise ValueError("Walking scenes use 1 to 64 stops instead of choices")
                if walk.guide and (walk.guide not in self.options or self.options[walk.guide].type != "toggle"):
                    raise ValueError(f"Unknown guide toggle {walk.guide}")
                if walk.picturebook:
                    left, right = walk.picturebook.limits(walk)
                    add(walk.picturebook.marker, IMAGE)
                    add(walk.picturebook.frame, IMAGE)
                else:
                    if any(s.cue for s in walk.stops):
                        raise ValueError("Walking cues need a picturebook path")
                    left, right = walk.bounds or (40, walk.width - 40)
                if not (40 <= left < right <= walk.width - 40) or not all(
                    left <= x <= right for x in [walk.spawn, *(s.x for s in walk.stops)]
                ):
                    raise ValueError("Spawn and stops must be on the deck")
                if len({s.x for s in walk.stops}) != len(walk.stops):
                    raise ValueError("Duplicate stop position")
                targets.update(s.scene for s in walk.stops)
                kind = (".field",) if walk.deck.lower().endswith(".field") else IMAGE
                add(walk.deck, kind)
                add(walk.actor, kind)
                add(walk.near, IMAGE)
        if targets - self.scenes.keys():
            raise ValueError(f"Missing scene {min(targets - self.scenes.keys())}")
        if self.campaign:
            for parts in self.campaign.models.values():
                for part in parts:
                    if part.texture:
                        media[part.texture] = (".png",)
        # Validate all branches, even when importing only one. A variant may
        # replace a story asset, never a plugin or a bundle.
        files = set(media)
        for replacements in self.variants.values():
            for source, path in replacements.items():
                if source not in media:
                    raise ValueError(f"Unknown story asset {source}")
                files.add(filename(path, media[source]))
        chosen = self.variants.get(platform, {})
        result = {key: chosen.get(key, key) for key in media}
        if self.gameProgram:
            program = filename(self.gameProgram.file, (".wasm",))
            if program == self.cameraProgram or program == getattr(self.stage, "program", None):
                raise ValueError("Use a separate main game program")
            files.add(program)
            result[program] = program
            for image in self.gameProgram.images:
                files.add(filename(image, (".png",)))
                result[image] = image
            if any(a.pack for a in self.gameProgram.animations) and not self.gameProgram.clipBundle:
                raise ValueError('Animations with "pack": true need a clipBundle')
            for target, path in self.gameProgram.clipBundle.items():
                files.add(filename(path, (".bundle",)))
                if platform == target:
                    result[path] = path
        if self.cameraProgram is not None:
            if not self.camera:
                raise ValueError("A cameraProgram needs a follow camera profile")
            program = filename(self.cameraProgram, (".wasm",))
            files.add(program)
            result[program] = program
        if self.stage:
            data = filename(self.stage.file, (".stage",))
            files.add(data)
            result[data] = data
            if isinstance(self.stage, field_format.Stage):
                program = filename(self.stage.program, (".wasm",))
                files.add(program)
                result[program] = program
            for target, path in self.stage.maps.items():
                files.add(filename(path, (".map",)))
                if target == platform:
                    result[path] = path
        for target, bundles in self.bundles.items():
            for path in bundles.values():
                files.add(filename(path, (".bundle",)))
                if platform == target:
                    result[path] = path
        for target, path in self.native.items():
            files.add(filename(path, (".dll",) if target == "windows" else (".so",)))
            if platform == target:
                result[path] = path
        if len({p.lower() for p in files}) != len(files):
            raise ValueError("Asset names differ only in case")
        return result

    def files(self, platform=PLATFORM):
        return set(self.resources(platform).values())

    def settings(self, saved, submitted=None):
        if submitted is not None and submitted.keys() != self.options.keys():
            raise ValueError(f"{self.name} options changed. Refresh the list.")
        result = {}
        for key, option in self.options.items():
            if submitted is not None:
                result[key] = option.check(submitted[key])
            else:
                try:
                    result[key] = option.check(saved.get(key))
                except ValueError:
                    result[key] = option.default
        return result

    def resolve(self, values, platform=PLATFORM):
        """Freeze the selected effects so a folder edit cannot silently change live data."""
        patches = []
        for patch in self.patches:
            if patch.platforms and platform not in patch.platforms:
                continue
            if patch.when and not values[patch.when]:
                continue
            row = patch.dict(exclude={"when", "platforms"})
            if not row["scale"]:
                del row["scale"]  # preserve frozen v1 records across player updates
            for scale in row.get("scale", {}).values():
                if isinstance(scale["by"], dict):
                    scale["by"] = values[scale["by"]["option"]]
            for field in ("set", "insert"):
                for key, cell in row[field].items():
                    if isinstance(cell, dict):
                        row[field][key] = values[cell["option"]]
            patches.append(row)
        extended = {}
        if self.gameProgram:
            # Records of packs without "abi": 2 stay as older players wrote them,
            # and records of packs without pack clips keep their earlier shape.
            program = self.gameProgram.dict(exclude={"abi", "images"} if self.gameProgram.abi == 1 else set())
            for animation in program["animations"]:
                if not animation["pack"]:
                    del animation["pack"]
            clips = program.pop("clipBundle")
            if platform in clips:
                program["clipBundle"] = {platform: clips[platform]}
            extended["gameProgram"] = program
        if self.cameraProgram:
            extended["cameraProgram"] = self.cameraProgram
        menu = [
            m.dict(exclude=({"slot"} if m.slot == "both" else set()) | (set() if m.direct else {"direct"}))
            for m in self.menu
            if not m.when or values[m.when]
        ]
        if self.encounters and menu:
            patches.extend(self.encounters.patches())
        if self.campaign:
            extended["campaign"] = self.campaign.dict()
            # The native list keeps its first card. Declarations of reusable
            # actions need not be in chapter order.
            if self.encounters:
                first = next(iter(self.encounters.quests.values())).quest
                actions = extended["campaign"]["actions"]
                primary = next(k for k, a in self.campaign.actions.items() if a.battle and a.battle.quest == first)
                extended["campaign"]["actions"] = {primary: actions[primary], **actions}
            extended["campaign"]["inputs"] = {
                name: list(self.options[name].choices).index(values[name]) if self.options[name].type == "select" else int(values[name])
                for name in self.campaign.inputs
            }
        exclude = set() if self.campaign else {"level", "layout", "widgets", "timers"}
        scenes = {key: s.dict(exclude=exclude) for key, s in self.scenes.items()}
        for scene in scenes.values():
            if scene["walk"]:
                walk = scene["walk"]
                walk["guide"] = values.get(walk["guide"], True)
                if walk["picturebook"]:
                    path = walk["picturebook"]["path"]
                    walk["bounds"] = [path[0][0], path[-1][0]]
                else:
                    # Older packs keep their exact activation record.
                    del walk["picturebook"]
                    for stop in walk["stops"]:
                        del stop["cue"]
            scene["text"] = re.sub(r"\{([a-z][a-z0-9_-]*)\}", lambda m: str(values.get(m[1], m[0])), scene["text"])
        return dict(
            id=self.id,
            name=self.name,
            version=self.version,
            patches=patches,
            scenes=scenes,
            **effects.resolve(self, values),
            **extended,
            characters={key: c.dict() for key, c in self.characters.items()},
            menu=menu,
            values=values,
        )
