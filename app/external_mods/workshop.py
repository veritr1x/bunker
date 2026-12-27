"""Author-facing, data-only campaign format. All names are local to one pack."""

import math
import sqlite3
from contextlib import closing
from typing import Literal

from pydantic.v1 import BaseModel, StrictBool, StrictFloat, StrictInt, conint, constr

from .formula import compile_formula

Id = constr(strict=True, regex=r"^[a-z][a-z0-9_-]{0,47}\Z")
Label = constr(strict=True, strip_whitespace=True, min_length=1, max_length=100)
Text = constr(strict=True, max_length=2048)
Value = conint(strict=True, ge=-1000000, le=1000000)
Number = StrictInt | StrictFloat
Point = tuple[Number, Number]
Position = tuple[Number, Number, Number]
Box = tuple[Number, Number, Number, Number]
Color = constr(strict=True, regex=r"^#[A-Fa-f0-9]{6}(?:[A-Fa-f0-9]{2})?\Z")
Delay = conint(strict=True, ge=100, le=3600000)


class Model(BaseModel):
    class Config:
        """Pydantic model configuration shared by workshop schemas."""

        extra = "forbid"
        allow_inf_nan = False


def between(value, low, high, what):
    """Validate that value lies between low and high and is finite."""
    if not low <= value <= high or not math.isfinite(value):
        raise ValueError(f"{what} must be between {low} and {high}")
    return value


def point(values):
    """Validate all coordinates of a point tuple."""
    for v in values:
        between(v, -1000, 1000, "Coordinate")


class Test(Model):
    min: Value = -1000000
    max: Value = 1000000


Conditions = dict[Id, Value | Test]


class NativeBattle(Model):
    chapter: conint(strict=True, ge=1, le=2147483647)
    quest: conint(strict=True, ge=1, le=2147483647)
    title: Label | None = None


Formula = constr(strict=True, strip_whitespace=True, min_length=1, max_length=512)


class Action(Model):
    when: Conditions = {}
    set: dict[Id, Value] = {}
    add: dict[Id, Value] = {}
    guard: Formula | None = None
    calc: dict[Id, Formula] = {}
    run: list[Id] = []
    goto: Id | None = None
    suspend: StrictBool = False
    finish: StrictBool = False
    battle: NativeBattle | None = None


class Event(Model):
    on: Literal["begin", "enter", "choice", "questStart", "victory", "defeat", "retreat"]
    scene: Id | None = None
    target: Id | None = None
    quest: conint(strict=True, ge=1, le=2147483647) | None = None
    action: Id


class Timer(Model):
    afterMs: Delay  # noqa: N815 - manifest schema field
    repeat: StrictBool = False
    action: Id


class Widget(Model):
    type: Literal["panel", "label", "image", "meter", "button"]
    rect: tuple[StrictInt, StrictInt, StrictInt, StrictInt]
    color: Color | None = None
    background: Color | None = None
    size: conint(strict=True, ge=10, le=120) = 20
    align: Literal["left", "center", "right"] = "center"
    text: Text = ""
    image: Label | None = None
    value: Id | None = None
    max: conint(strict=True, ge=1, le=1000000) = 100
    action: Id | None = None
    bind: conint(strict=True, ge=1, le=9) | None = None
    when: Conditions = {}


class Keyframe(Model):
    phase: Number
    at: Position = (0, 0, 0)
    rotate: Position = (0, 0, 0)


class Part(Model):
    id: Id | None = None
    parent: Id | None = None
    pivot: Position = (0, 0, 0)
    cycle: Literal["time", "distance", "idle"] = "time"
    frames: list[Keyframe] = []
    texture: Label | None = None
    uv: list[Point] = []
    shape: Literal["box", "cylinder", "cone", "orb", "mesh"]
    at: Position = (0, 0, 0)
    size: Position = (1, 1, 1)
    rotate: Position = (0, 0, 0)
    color: Color
    lit: StrictBool = True
    motion: Literal["still", "bob", "spin", "step", "swing"] = "still"
    amount: Number = 0
    rate: Number = 1
    vertices: list[Position] = []
    faces: list[tuple[StrictInt, StrictInt, StrictInt]] = []

    def validate_shape(self):
        point(self.at)
        point(self.rotate)
        point(self.pivot)
        if self.frames:
            between(len(self.frames), 2, 64, "Animation keys")
            last = -1
            for frame in self.frames:
                between(frame.phase, 0, 0.99999, "Key phase")
                if frame.phase - last < 0.00001:
                    raise ValueError("Animation phases must increase")
                last = frame.phase
                point(frame.at)
                point(frame.rotate)
            if self.frames[0].phase != 0 or not self.rate:
                raise ValueError("Start at phase zero and supply a nonzero playback rate")
        elif self.cycle != "time":
            raise ValueError("A motion cycle needs keyframes")
        if self.texture:
            if self.shape != "mesh" or len(self.uv) != len(self.vertices):
                raise ValueError("A textured mesh needs one UV pair per vertex")
            if not self.texture.lower().endswith(".png"):
                raise ValueError("Use a PNG for a 3D texture")
            for pair in self.uv:
                for coordinate in pair:
                    between(coordinate, -64, 64, "Texture coordinate")
        elif self.uv:
            raise ValueError("UV coordinates need a mesh texture")
        for s in self.size:
            between(s, 0.001, 2000, "Model dimension")
        between(self.amount, -360, 360, "Motion amount")
        between(self.rate, -10, 10, "Motion rate")
        if len(self.color) != 7:
            raise ValueError("A 3D material needs an opaque #RRGGBB color")
        if self.shape == "mesh":
            between(len(self.vertices), 3, 8192, "Vertex count")
            between(len(self.faces), 1, 12000, "Face count")
            # Bound vertex transforms as well as face work for instanced models.
            if len(self.vertices) > 3 * len(self.faces):
                raise ValueError("Remove unreferenced vertices from this mesh")
            for p in self.vertices:
                point(p)
            for tri in self.faces:
                if len(set(tri)) != 3 or min(tri) < 0 or max(tri) >= len(self.vertices):
                    raise ValueError("Invalid triangle in mesh")
            return len(self.faces)
        if self.vertices or self.faces:
            raise ValueError("Only meshes take vertices and faces")
        return {"box": 12, "cylinder": 48, "cone": 24, "orb": 120}[self.shape]


class Order(Model):
    move: Literal["hold", "follow", "patrol", "flee"] = "hold"
    when: Conditions = {}
    distance: Number = 1.5
    action: Id | None = None
    radius: Number = 2
    intervalMs: Delay = 1000  # noqa: N815 - manifest schema field


class Actor(Model):
    id: Id | None = None
    model: Id
    at: Position
    yaw: Number = 0
    scale: Number = 1
    speed: Number = 3
    when: Conditions = {}
    path: list[Point] = []
    orders: list[Order] = []
    shadow: Number = 0


class Camera(Model):
    yaw: Number = 0
    pitch: Number = 30
    span: Number = 10
    target: Point | None = None
    ease: Number = 0.45
    when: Conditions = {}


class Trigger(Model):
    at: Point
    radius: Number = 1.6
    label: Label | None = None  # omitted for a proximity trigger
    action: Id
    when: Conditions = {}


class Level(Model):
    bounds: Box
    spawn: Point
    player: Id
    speed: Number = 4
    shadow: Number = 0.42
    sky: Color = "#5f777f"
    fog: Color = "#d6d5c8"
    blockers: list[Box] = []
    cameras: list[Camera] = [Camera()]
    actors: list[Actor] = []
    triggers: list[Trigger] = []


class Campaign(Model):
    revision: conint(strict=True, ge=1, le=65535) = 1
    variables: dict[Id, Value] = {}
    actions: dict[Id, Action] = {}
    events: list[Event] = []
    models: dict[Id, list[Part]] = {}
    inputs: list[Id] = []
    cover: Label | None = None

    def check(self, mod, add_image):
        if self.cover:
            add_image(self.cover)
        if not mod.menu:
            raise ValueError("A campaign needs an in-game menu entry")
        between(len(self.variables) + len(self.inputs), 0, 128, "Campaign variables")
        between(len(self.actions), 0, 512, "Actions")
        between(len(self.events), 0, 256, "Event handlers")
        between(len(self.models), 0, 256, "Models")
        names = set(self.variables)
        for key in self.inputs:
            opt = mod.options.get(key)
            if key in names or not opt or opt.type not in ("toggle", "slider", "select"):
                raise ValueError(f"Expected a unique toggle, slider or select input {key}")
            if opt.type == "slider":
                between(opt.min, -1000000, 1000000, "Slider minimum")
                between(opt.max, -1000000, 1000000, "Slider maximum")
            names.add(key)

        def condition(tests):
            between(len(tests), 0, 32, "Conditions")
            for name, test in tests.items():
                if name not in names:
                    raise ValueError(f"Unknown variable {name}")
                if isinstance(test, Test) and test.min > test.max:
                    raise ValueError(f"Reversed condition for {name}")

        def action(key):
            if key not in self.actions:
                raise ValueError(f"Unknown action {key}")
            return self.actions[key]

        linked = {}
        if mod.encounters:
            linked = {f.quest: f.title for f in mod.encounters.quests.values()}
        var = {name: i for i, name in enumerate([*self.variables, *self.inputs])}
        words = 0
        for name, item in self.actions.items():
            condition(item.when)
            writes = [*item.set, *item.add, *item.calc]
            if set(writes) - self.variables.keys():
                raise ValueError(f"Action {name} can write only declared variables")
            if len(set(writes)) != len(writes):
                raise ValueError(f"Action {name} cannot write the same variable twice")
            between(len(item.calc), 0, 16, "Calculations per action")
            between(len(item.run), 0, 16, "Calls per action")
            for call in item.run:
                sub = action(call)
                if sub.run or sub.goto or sub.suspend or sub.finish or sub.battle:
                    raise ValueError("Run can only call actions that update variables without further calls")
            for formula in [item.guard, *item.calc.values()]:
                if formula:
                    words += len(compile_formula(formula, var))
            between(words, 0, 32768, "Total formula size")
            if item.goto and item.goto not in mod.scenes:
                raise ValueError(f"Unknown scene {item.goto}")
            if item.battle:
                if any(entry.slot != "subquests" for entry in mod.menu):
                    raise ValueError("Open native battles from the Subquests slot")
                if mod.encounters and item.battle.quest in linked:
                    if item.battle.chapter != mod.encounters.chapter or item.battle.title != linked[item.battle.quest]:
                        raise ValueError("Use the encounter name to open its confirmation")
                elif item.battle.title:
                    for table, key, value in (
                        ("m_event_quest_chapter", "EventQuestChapterId", item.battle.chapter),
                        ("m_quest", "QuestId", item.battle.quest),
                    ):
                        if not any(p.table == table and p.insert.get(key) == value and not p.when and not p.platforms for p in mod.patches):
                            raise ValueError("Only name native encounters created by this campaign")
            if item.finish and (item.goto or item.suspend or item.battle):
                raise ValueError("A finish action already closes the campaign")
            if not (writes or item.run or item.goto or item.suspend or item.finish or item.battle):
                raise ValueError(f"Empty action {name}")
        attached = {a.battle.quest for a in self.actions.values() if a.battle and a.battle.title}
        if linked.keys() - attached:
            raise ValueError("Every encounter needs a battle action")
        if len({a.battle.chapter for a in self.actions.values() if a.battle and a.battle.title}) > 1:
            raise ValueError("Keep the encounters of one campaign in the same Subquests chapter")
        for event in self.events:
            handler = action(event.action)
            if handler.battle and event.on != "choice":
                raise ValueError("Starting a battle requires a player choice, prompt or button")
            native = event.on in ("questStart", "victory", "defeat", "retreat")
            if event.quest and not native:
                raise ValueError("Only native quest events take a quest number")
            if event.target and event.on != "choice":
                raise ValueError("Only choice events take a target")
            for scene in (event.scene, event.target):
                if scene and scene not in mod.scenes:
                    raise ValueError(f"Unknown scene {scene}")
            if event.on == "enter" and (handler.goto or handler.suspend or handler.finish):
                raise ValueError("An enter handler can only change variables")
            if native and handler.suspend:
                raise ValueError("A native event cannot suspend an already closed story")
        costs = {}
        textures = set()
        for key, model in self.models.items():
            between(len(model), 1, 256, "Parts per model")
            parts = set()
            for part in model:
                if part.parent and part.parent not in parts:
                    raise ValueError(f"Declare parent {part.parent} before its children in {key}")
                if part.id:
                    if part.id in parts:
                        raise ValueError(f"Duplicate part {part.id} in {key}")
                    parts.add(part.id)
                if part.texture:
                    textures.add(part.texture)
                    add_image(part.texture)
            costs[key] = sum(p.validate_shape() for p in model)
        between(len(textures), 0, 32, "Model textures")

        for name, scene in mod.scenes.items():
            if scene.level and (scene.walk or scene.choices or scene.layout == "custom"):
                raise ValueError(f"Use level triggers or buttons in {name}")
            if scene.layout == "custom" and (scene.walk or scene.choices or not scene.widgets):
                raise ValueError("A custom screen uses widgets in place of dialogue or walking")
            between(len(scene.timers), 0, 32, "Scene timers")
            for timer in scene.timers:
                handler = action(timer.action)
                if handler.battle:
                    raise ValueError("A timer cannot start a native battle")
                if handler.goto and timer.afterMs < 500:
                    raise ValueError("A timed scene transition needs at least 500 ms")
            between(len(scene.widgets), 0, 64, "Scene widgets")
            bindings = set()
            buttons = []
            for w in scene.widgets:
                condition(w.when)
                x, y, width, height = w.rect
                if min(x, y) < 0 or min(width, height) < 1 or x + width > 1280 or y + height > 720:
                    raise ValueError(f"Widget outside the 1280 by 720 canvas in {name}")
                if w.type == "button":
                    action(w.action)
                    if width < 36 or height < 36 or (x < 1242 and x + width > 1091 and y < 73 and y + height > 36):
                        raise ValueError("Buttons need a 36 by 36 target clear of Back")
                    if w.bind is not None:
                        if w.bind in bindings:
                            raise ValueError(f"Duplicate input {w.bind} in {name}")
                        bindings.add(w.bind)
                    for a, b, c, d in buttons:
                        if x < c and x + width > a and y < d and y + height > b:
                            raise ValueError(f"Overlapping buttons in {name}")
                    buttons.append((x, y, x + width, y + height))
                elif w.action or w.bind:
                    raise ValueError("Only buttons take an action or binding")
                if (w.type == "image") != bool(w.image):
                    raise ValueError("Image widgets need a file")
                if w.image:
                    add_image(w.image)
                if (w.type == "meter") != bool(w.value) or (w.value and w.value not in names):
                    raise ValueError("Meters need a declared variable")
            level = scene.level
            if level:
                check_level(level, costs, condition, action)


def check_level(level, costs, condition, action):
    """Validate a level's geometry, cameras, triggers, actors and orders."""
    left, bottom, right, top = level.bounds
    point(level.bounds)
    between(right - left, 1, 2000, "Level width")
    between(top - bottom, 1, 2000, "Level depth")
    between(level.speed, 0.1, 30, "Player speed")
    between(level.shadow, 0, 10, "Player shadow")
    if len(level.sky) != 7 or len(level.fog) != 7:
        raise ValueError("Sky and fog need opaque colors")
    between(len(level.blockers), 0, 128, "Blockers")
    for rect in level.blockers:
        point(rect)
        if rect[0] >= rect[2] or rect[1] >= rect[3]:
            raise ValueError("Invalid blocker bounds")

    def walkable(p):
        x, z = p
        return left <= x <= right and bottom <= z <= top and not any(a < x < c and b < z < d for a, b, c, d in level.blockers)

    if not walkable(level.spawn):
        raise ValueError("Player spawn is not walkable")
    between(len(level.cameras), 1, 16, "Cameras")
    for cam in level.cameras:
        condition(cam.when)
        between(cam.yaw, -360, 360, "Camera yaw")
        between(cam.pitch, 10, 90, "Camera pitch")
        between(cam.span, 2, 200, "Camera span")
        between(cam.ease, 0, 30, "Camera easing")
        if cam.target:
            point(cam.target)
    if level.cameras[-1].when:
        raise ValueError("End the camera list with an unconditional view")
    between(len(level.triggers), 0, 128, "Triggers")
    for trigger in level.triggers:
        if action(trigger.action).battle and not trigger.label:
            raise ValueError("A native battle needs an interaction prompt")
        condition(trigger.when)
        point(trigger.at)
        between(trigger.radius, 0.05, 100, "Trigger radius")
    between(len(level.actors), 0, 512, "Actors")
    named = [a.id for a in level.actors if a.id]
    if len(named) != len(set(named)):
        raise ValueError("Actor IDs must be unique in one level")
    triangles = 0
    for model in [level.player, *(a.model for a in level.actors)]:
        if model not in costs:
            raise ValueError(f"Unknown model {model}")
        triangles += costs[model]
    between(triangles, 1, 60000, "Level triangles")
    for actor in level.actors:
        point(actor.at)
        between(actor.speed, 0.1, 30, "Actor speed")
        between(actor.scale, 0.01, 100, "Actor scale")
        between(actor.yaw, -360, 360, "Actor rotation")
        between(actor.shadow, 0, 10, "Actor shadow")
        between(len(actor.orders), 0, 16, "Actor orders")
        between(len(actor.path), 0, 64, "Patrol points")
        condition(actor.when)
        if actor.path and not all(map(walkable, actor.path)):
            raise ValueError("Patrol points must be walkable")
        if (actor.path or any(o.move != "hold" for o in actor.orders)) and not walkable((actor.at[0], actor.at[2])):
            raise ValueError("Moving actor spawn is not walkable")
        for order in actor.orders:
            if order.move == "patrol" and not actor.path:
                raise ValueError("A patrol needs a path")
            condition(order.when)
            between(order.distance, 0, 2000, "Following distance")
            between(order.radius, 0.05, 2000, "Action radius")
            if order.action and action(order.action).battle:
                raise ValueError("An actor order cannot start a native battle")


MOVES = ("attack", "evade", "next", "previous", "target")


class Beat(Model):
    at: conint(strict=True, ge=0, le=600) = 0
    input: Literal["attack", "evade", "next", "previous", "target"]


class Technique(Model):
    slot: conint(strict=True, ge=1, le=4)
    label: constr(strict=True, strip_whitespace=True, min_length=1, max_length=16)
    quest: conint(strict=True, ge=0, le=2147483647) = 0
    cooldown: conint(strict=True, ge=10, le=1800)
    steps: list[Beat]
    when: Id | None = None

    def check(self, options):
        if self.when and (self.when not in options or options[self.when].type != "toggle"):
            raise ValueError(f"Unknown toggle {self.when}")
        if not self.label.isprintable() or "<" in self.label or ">" in self.label or len(self.label.encode()) > 48:
            raise ValueError("Technique labels must be plain text up to 48 bytes")
        between(len(self.steps), 1, 16, "Technique steps")
        times = [step.at for step in self.steps]
        if times[0] or times != sorted(set(times)) or times[-1] >= self.cooldown:
            raise ValueError("Technique steps start at zero and increase to less than the cooldown")


class Tactic(Model):
    actor: Literal["player", "ally", "enemy"]
    quest: conint(strict=True, ge=0, le=2147483647) = 0
    slot: conint(strict=True, ge=0, le=16) = 0
    wave: conint(strict=True, ge=0, le=65535) = 0
    after: conint(strict=True, ge=0, le=1000000) = 0
    until: conint(strict=True, ge=1, le=1000000) | None = None
    hpAtLeast: conint(strict=True, ge=1, le=100) = 1  # noqa: N815 - manifest schema field
    hpAtMost: conint(strict=True, ge=1, le=100) = 100  # noqa: N815 - manifest schema field
    state: conint(strict=True, ge=0, le=255) | None = None
    nextState: conint(strict=True, ge=0, le=255) | None = None  # noqa: N815 - manifest schema field
    dodgeLead: conint(strict=True, ge=0, le=20) | None = None  # noqa: N815 - manifest schema field
    every: conint(strict=True, ge=1, le=100) = 1
    priority: conint(strict=True, ge=-100, le=100) = 0
    recovery: conint(strict=True, ge=10, le=1800) | None = None
    windup: conint(strict=True, ge=10, le=180) | None = None
    action: Literal["normal", "attack", "evade", "attackAndEvade"] = "normal"
    target: Literal["normal", "weakest", "strongest", "first", "last"] = "normal"
    when: Id | None = None

    def check(self, options):
        if self.when and (self.when not in options or options[self.when].type != "toggle"):
            raise ValueError(f"Unknown toggle {self.when}")
        if self.hpAtLeast > self.hpAtMost:
            raise ValueError("The lower HP bound cannot exceed the upper bound")
        if self.until is not None and self.until <= self.after:
            raise ValueError("The last tick must be later than the first")
        if self.dodgeLead is not None and self.action not in ("evade", "attackAndEvade"):
            raise ValueError("Dodge timing needs an evade action")
        if self.actor != "enemy" and self.windup:
            raise ValueError("Only enemies announce attacks")
        if self.actor != "player" and (self.action != "normal" or self.target != "normal"):
            raise ValueError("Manual inputs and party targeting apply to the controlled player")
        if self.actor == "player" and self.priority:
            raise ValueError("Priority selects among allies or enemies")


def derived(active):
    """Encode enabled tactics and techniques into the host's derived config files."""
    from lunar_base.web import config  # noqa: PLC0415 - uses runtime-configured Lunar Base web config

    root = config.GAME_DB_PATH.parent
    tactics = []
    # Preserve RTA2 output for older packs and previously resolved profiles.
    stateful = any(
        rule.get("hpAtLeast", 1) != 1 or any(rule.get(key) is not None for key in ("state", "nextState", "until", "dodgeLead"))
        for mod in active
        for rule in mod.get("battleAI", [])
    )
    buttons = []
    scoped = False
    for mod in active:
        for move in mod.get("techniques", []):
            scoped |= bool(move["quest"])
            fields = [move["quest"], move["slot"], move["cooldown"], move["label"].encode().hex(), len(move["steps"])]
            for step in move["steps"]:
                fields.extend([step["at"], MOVES.index(step["input"])])
            buttons.append(" ".join(map(str, fields)) + "\n")
        for rule in mod.get("battleAI", []):
            quest = rule.get("quest", 0)
            scoped |= bool(quest)
            fields = [
                quest,
                ["player", "ally", "enemy"].index(rule["actor"]),
                *[rule[k] or 0 for k in ("slot", "wave", "after", "hpAtMost", "every", "priority", "recovery", "windup")],
                ["normal", "attack", "evade", "attackAndEvade"].index(rule["action"]),
                ["normal", "weakest", "strongest", "first", "last"].index(rule["target"]),
            ]
            if stateful:
                for key, default in (("hpAtLeast", 1), ("state", -1), ("nextState", -1), ("until", 0), ("dodgeLead", 5)):
                    value = rule.get(key)
                    fields.append(value if value is not None else default)
            tactics.append(" ".join(map(str, fields)) + "\n")
    between(len(tactics), 0, 4096, "Enabled tactics")
    between(len(buttons), 0, 1024, "Enabled techniques")
    fmt = "RTA3" if stateful else "RTA2"
    ai = (f"{fmt} {len(tactics)}\n" + "".join(tactics)).encode("ascii") if tactics else None
    moves = (f"RTM1 {len(buttons)}\n" + "".join(buttons)).encode("ascii") if buttons else None
    quests = scoped or any(m.get("campaign") and m["menu"] for m in active)
    return [
        (root / "external-tactics.conf", ai),
        (root / "external-techniques.conf", moves),
        (root / "external-quests.conf", b"on\n" if quests else None),
    ]


def signed_in(active):
    """Allow the first Apply while the game is already signed in."""
    if not any(m.get("campaign") and m["menu"] for m in active):
        return []
    from lunar_base.web import config  # noqa: PLC0415 - uses runtime-configured Lunar Base web config

    db = config.GAME_DB_PATH
    key = None
    if db.is_file():
        try:
            from pod_database import database_uri  # noqa: PLC0415 - the mod tools load this module without the app

            with closing(sqlite3.connect(database_uri(db, "mode=ro"), uri=True)) as conn:
                row = conn.execute(
                    "SELECT user_id, register_datetime FROM users WHERE uuid = (SELECT uuid FROM sessions ORDER BY rowid DESC LIMIT 1)"
                ).fetchone()
            if row and row[0] > 0 and row[1] >= 0:
                key = f"{row[0]}-{row[1]}".encode("ascii")
        except sqlite3.Error:
            # The server refreshes this marker on the next sign-in.
            return []
    return [(db.parent / "external-current", key)]
