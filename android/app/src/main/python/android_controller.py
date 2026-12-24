"""The controller: what each button does on each of the game's screens, and how it feels.

Writes tools/controller.conf, which the game's controller code reads (controller_rules.c:
PadInput.java on Android when the game's window takes the controller, LunarPad.m on iPhone and
iPad when the file changes), so a change applies on the way back to the game, with no restart.
"""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlencode

import bunker_text
import input_bindings
from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from lunar_base.web import config
from markupsafe import Markup, escape
from pod_template_cache import page_templates as templates

router = APIRouter()

SWITCH = [("on", "pods.controller.option.on"), ("off", "pods.controller.option.off")]
# Each setting, in the file's order: its values as controller_rules.c reads them, and their words' keys.
OPTIONS = {
    "gamepad": SWITCH,
    "cursor_speed": [
        ("slow", "pods.controller.option.slow"),
        ("normal", "pods.controller.option.normal"),
        ("fast", "pods.controller.option.fast"),
    ],
    "dead_zone": [
        ("small", "pods.controller.option.small"),
        ("normal", "pods.controller.option.normal"),
        ("large", "pods.controller.option.large"),
    ],
    "direct_buttons": SWITCH,
    "walk_toggle": SWITCH,
    "touchpad": SWITCH,
    "ring_fade": SWITCH,
}
DEFAULTS = {
    "gamepad": "on",
    "cursor_speed": "normal",
    "dead_zone": "normal",
    "direct_buttons": "on",
    "walk_toggle": "on",
    "touchpad": "on",
    "ring_fade": "on",
}
# The DualSense touchpad is read on iPhone and iPad (ios_runtime turns this on); Android gives the app no touchpad of its own.
TOUCHPAD = False

# What each button does: its id (controller_rules.c's, lower case, for those it has), its name on each
# pad, then the field, a battle and the menus, all as catalogue keys. An empty place is a button that
# does nothing there. The first five are the same everywhere.
LAYOUT = [
    {
        "id": "stick",
        "xbox": "pods.controller.button.stick.xbox",
        "playstation": "pods.controller.button.stick.playstation",
        "field": "pods.controller.action.move",
        "battle": "pods.controller.action.move",
        "menus": "pods.controller.action.scroll",
    },
    {
        "id": "aim",
        "xbox": "pods.controller.button.aim.xbox",
        "playstation": "pods.controller.button.aim.playstation",
        "playstation_touchpad": "pods.controller.button.aim.playstation_touchpad",
        "field": "pods.controller.action.cursor",
        "battle": "pods.controller.action.cursor",
        "menus": "pods.controller.action.cursor",
    },
    {
        "id": "a",
        "xbox": "pods.controller.button.a.xbox",
        "playstation": "pods.controller.button.a.playstation",
        "playstation_touchpad": "pods.controller.button.a.playstation_touchpad",
        "field": "pods.controller.action.tap_or_use",
        "battle": "pods.controller.action.tap_or_ok",
        "menus": "pods.controller.action.tap_or_ok",
    },
    {
        "id": "launcher",
        "xbox": "pods.controller.button.launcher.xbox",
        "playstation": "pods.controller.button.launcher.playstation",
        "field": "pods.controller.action.bunker",
        "battle": "pods.controller.action.bunker",
        "menus": "pods.controller.action.bunker",
    },
    {
        "id": "b",
        "xbox": "pods.controller.button.b.xbox",
        "playstation": "pods.controller.button.b.playstation",
        "field": "pods.controller.action.back",
        "battle": "pods.controller.action.back",
        "menus": "pods.controller.action.back",
    },
    {
        "id": "x",
        "xbox": "pods.controller.button.x.xbox",
        "playstation": "pods.controller.button.x.playstation",
        "field": "pods.controller.action.auto_run",
        "battle": "pods.controller.action.skill_1",
        "menus": "",
    },
    {
        "id": "y",
        "xbox": "pods.controller.button.y.xbox",
        "playstation": "pods.controller.button.y.playstation",
        "field": "pods.controller.action.skip",
        "battle": "pods.controller.action.skip_or_skill_2",
        "menus": "pods.controller.action.skip",
    },
    {
        "id": "lb",
        "xbox": "pods.controller.button.lb.xbox",
        "playstation": "pods.controller.button.lb.playstation",
        "field": "",
        "battle": "pods.controller.action.prev_ally",
        "menus": "pods.controller.action.prev_tab",
    },
    {
        "id": "rb",
        "xbox": "pods.controller.button.rb.xbox",
        "playstation": "pods.controller.button.rb.playstation",
        "field": "",
        "battle": "pods.controller.action.next_ally",
        "menus": "pods.controller.action.next_tab",
    },
    {
        "id": "lt",
        "xbox": "pods.controller.button.lt.xbox",
        "playstation": "pods.controller.button.lt.playstation",
        "field": "",
        "battle": "pods.controller.action.companion",
        "menus": "",
    },
    {
        "id": "rt",
        "xbox": "pods.controller.button.rt.xbox",
        "playstation": "pods.controller.button.rt.playstation",
        "field": "",
        "battle": "pods.controller.action.own_skill",
        "menus": "",
    },
    {
        "id": "l3",
        "xbox": "pods.controller.button.l3.xbox",
        "playstation": "pods.controller.button.l3.playstation",
        "field": "pods.controller.action.walk",
        "battle": "",
        "menus": "",
    },
    {
        "id": "r3",
        "xbox": "pods.controller.button.r3.xbox",
        "playstation": "pods.controller.button.r3.playstation",
        "field": "",
        "battle": "pods.controller.action.next_target",
        "menus": "",
    },
    {
        "id": "menu",
        "xbox": "pods.controller.button.menu.xbox",
        "playstation": "pods.controller.button.menu.playstation",
        "field": "pods.controller.action.menu",
        "battle": "pods.controller.action.battle_menu",
        "menus": "pods.controller.action.menu",
    },
    {
        "id": "dpad_up",
        "xbox": "pods.controller.button.dpad_up.xbox",
        "playstation": "pods.controller.button.dpad_up.playstation",
        "field": "pods.controller.action.move",
        "battle": "pods.controller.action.battle_auto",
        "menus": "pods.controller.action.scroll",
    },
    {
        "id": "dpad_right",
        "xbox": "pods.controller.button.dpad_right.xbox",
        "playstation": "pods.controller.button.dpad_right.playstation",
        "field": "pods.controller.action.move",
        "battle": "pods.controller.action.battle_speed",
        "menus": "pods.controller.action.scroll",
    },
]
# The guide, laid out as the game's own Help: sections, each with topics. A topic names the buttons lit
# on its picture of the controller (also the names its text may use), and which sketch of the screen it shows.
GUIDE = [
    (
        "pods.controller.section.basics",
        [
            {"id": "move", "lit": ("stick", "dpad", "aim"), "scene": "move"},
            {"id": "tap", "lit": ("a", "b", "y"), "scene": "tap"},
            {"id": "confirm", "lit": ("a", "b"), "scene": "confirm", "keys": "pods.controller.guide.confirm.keys"},
            {"id": "bunker", "lit": ("launcher",), "scene": "bunker"},
        ],
    ),
    (
        "pods.controller.section.field",
        [
            {"id": "autorun", "lit": ("x",), "scene": "autorun"},
            {"id": "walk", "lit": ("l3",), "scene": "walk"},
            {"id": "prompt", "lit": ("a",), "scene": "prompt", "keys": "pods.controller.guide.prompt.keys"},
            {"id": "menu", "lit": ("menu",), "scene": "menu"},
        ],
    ),
    (
        "pods.controller.section.battle",
        [
            {"id": "select", "lit": ("lb", "rb"), "scene": "select"},
            {"id": "skills", "lit": ("x", "y", "rt"), "scene": "skills"},
            {"id": "companion", "lit": ("lt", "x", "y", "rt"), "scene": "companion"},
            {"id": "system", "lit": ("dpad_up", "dpad_right", "menu"), "scene": "system"},
            {"id": "target", "lit": ("r3",), "scene": "target"},
        ],
    ),
    (
        "pods.controller.section.menus",
        [
            {"id": "tabs", "lit": ("lb", "rb", "menu"), "scene": "tabs"},
            {"id": "lists", "lit": ("stick", "dpad"), "scene": "lists", "keys": "pods.controller.guide.lists.keys"},
        ],
    ),
]
# On Windows and Linux (reincomp) every button has a key as well: the row's id, its key's words.
KEYS = {
    "stick": "pods.controller.key.stick",
    "dpad": "pods.controller.key.stick",
    "aim": "pods.controller.key.aim",
    "a": "pods.controller.key.a",
    "launcher": "pods.controller.key.launcher",
    "b": "pods.controller.key.b",
    "x": "pods.controller.key.x",
    "y": "pods.controller.key.y",
    "lb": "pods.controller.key.lb",
    "rb": "pods.controller.key.rb",
    "lt": "pods.controller.key.lt",
    "rt": "pods.controller.key.rt",
    "l3": "pods.controller.key.l3",
    "r3": "pods.controller.key.r3",
    "menu": "pods.controller.key.menu",
    "dpad_up": "pods.controller.key.dpad_up",
    "dpad_right": "pods.controller.key.dpad_right",
}
# The two makers' marks for the switch between button names: path data, kept beside this file.
LOGOS = json.loads(Path(__file__).with_name("controller_logos.json").read_text(encoding="utf-8"))
# The whole D-pad, for the guide's words; the table lists its two directions that act in a battle.
DPAD = {"xbox": "pods.controller.button.dpad.xbox", "playstation": "pods.controller.button.dpad.playstation"}
# Each pad, its name's key; each setting, its label's and its explanation's.
PADS = {"xbox": "pods.controller.pad.xbox", "playstation": "pods.controller.pad.playstation"}
OPTIONS["native_movement"] = SWITCH
DEFAULTS["native_movement"] = "on"
LABELS = {
    "gamepad": ("pods.controller.setting.gamepad", "pods.controller.setting.gamepad_info"),
    "cursor_speed": ("pods.controller.setting.cursor_speed", "pods.controller.setting.cursor_speed_info"),
    "dead_zone": ("pods.controller.setting.dead_zone", "pods.controller.setting.dead_zone_info"),
    "direct_buttons": ("pods.controller.setting.direct_buttons", "pods.controller.setting.direct_buttons_info"),
    "walk_toggle": ("pods.controller.setting.walk_toggle", "pods.controller.setting.walk_toggle_info"),
    "touchpad": ("pods.controller.setting.touchpad", "pods.controller.setting.touchpad_info"),
    "ring_fade": ("pods.controller.setting.ring_fade", "pods.controller.setting.ring_fade_info"),
    "native_movement": ("pods.controller.setting.native_movement", "pods.controller.setting.native_movement_info"),
}


def conf_path():
    """Path of the controller.conf settings file."""
    return config.DATA_DIR / "controller.conf"


def read_settings(path=None):
    """Read controller settings from path, or return defaults when it cannot be read."""
    try:
        lines = (path or conf_path()).read_text().splitlines()
    except (OSError, ValueError):  # missing, or not text
        lines = ()
    return parse_settings(lines)


def parse_settings(lines):
    """Read the supported choices from one snapshot of controller.conf."""
    settings = dict(DEFAULTS)
    for line in lines:
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if key in OPTIONS and value in dict(OPTIONS[key]):
            settings[key] = value
    return settings


def write_settings(path=None, *, bindings=None, device="android", **choices):
    """Validate and write controller settings and input bindings atomically."""
    settings = dict(DEFAULTS)
    for key, raw in choices.items():
        value = read_settings(path)[key] if key in ("gamepad", "native_movement") and raw is None else raw
        if key not in OPTIONS or value not in dict(OPTIONS[key]):
            raise ValueError(bunker_text.t("pods.controller.unknown_setting"))
        settings[key] = value
    path = path or conf_path()

    text = "".join(f"{key}={settings[key]}\n" for key in OPTIONS) + input_bindings.serialize(path, bindings, device)
    with NamedTemporaryFile(dir=path.parent, delete=False) as pending:
        try:
            pending.write(text.encode("ascii"))
            pending.close()
            Path(pending.name).replace(path)
        finally:
            pending.close()
            Path(pending.name).unlink(missing_ok=True)


def _key_markup(text):
    """Escape text and mark control-delimited key terms as key spans."""
    return Markup(str(escape(text)).replace("\x01", '<span class="key">').replace("\x02", "</span>"))  # noqa: S704 - escaped before fixed spans


def marked(key, names):
    """A topic's sentence with each button's name marked as a key term, as the game's Help marks its own."""
    text = bunker_text.t(key, **{name: f"\x01{value}\x02" for name, value in names.items()})
    return _key_markup(text)


def platform(state):
    """Where these pages run, for the controller: "phone", "windows", "linux", or None.

    None is a Windows or Linux player that has not said it has the controls (an older reincomp on a newer Bunker).
    """
    if not getattr(state, "desktop_pods", False):
        return "phone"
    desktop = getattr(state, "desktop_controller", None)
    return desktop if desktop in ("windows", "linux") else None


def topic_keys(topic, names):
    """A topic's line of keys: each lit button's key, marked as the buttons' names are, with the button it stands for."""
    if "keys" in topic:  # the keys are not the lit buttons' own: the words say which they are
        return _key_markup(bunker_text.t(topic["keys"]))
    pairs = [
        bunker_text.t("pods.controller.guide.key_for", name=f"\x01{bunker_text.t(KEYS[button])}\x02", button=names[button])
        for button in topic["lit"]
    ]
    text = bunker_text.t("pods.controller.guide.keyboard", keys=bunker_text.t("pods.controller.guide.key_join").join(pairs))
    return _key_markup(text)


def guide(pad, name, keys=False):
    """The guide's sections for one pad: each topic's title, marked text, lit buttons and sketch."""
    names = {row["id"]: bunker_text.t(row.get(name, row[pad])) for row in LAYOUT}
    names["dpad"] = bunker_text.t(DPAD[pad])
    return [
        {
            "title": title,
            "topics": [
                {
                    **topic,
                    "title": f"pods.controller.guide.{topic['id']}.title",
                    "text": marked(f"pods.controller.guide.{topic['id']}.text", names),
                    "keyboard": topic_keys(topic, names) if keys else "",
                }
                for topic in topics
            ],
        }
        for title, topics in GUIDE
    ]


def page(pad, settings, touchpad=None, keys=False):
    """What controller.html draws: the layout with one pad's button names, and the settings.

    keys: a Windows or Linux player, where each button has a key too.
    """
    pad = pad if pad in PADS else "xbox"
    shown = TOUCHPAD if touchpad is None else touchpad
    # Where the DualSense touchpad is read, the PlayStation names say what it does.
    name = "playstation_touchpad" if shown and pad == "playstation" else pad
    rows = [
        {"button": row.get(name, row[pad]), "key": KEYS[row["id"]], "field": row["field"], "battle": row["battle"], "menus": row["menus"]}
        for row in LAYOUT
    ]
    options = [(key, *LABELS[key], values) for key, values in OPTIONS.items() if key != "touchpad" or shown]
    columns = [
        ("field", "pods.controller.column.field"),
        ("battle", "pods.controller.column.battle"),
        ("menus", "pods.controller.column.menus"),
    ]
    # The visual guide can switch pad and keyboard without discarding an
    # unsaved change in the settings form. Keep the existing button catalogue.
    controls = {brand: {row["id"]: bunker_text.t(row[brand]) for row in LAYOUT} for brand in PADS}
    for brand in PADS:
        controls[brand]["dpad"] = bunker_text.t(DPAD[brand])
    return {
        "controls": controls,
        "keys": keys,
        "columns": columns,
        "guide": guide(pad, name, keys),
        "logos": LOGOS,
        "active": "controller",
        "pad": pad,
        "pads": list(PADS.items()),
        "rows": rows,
        "settings": settings,
        "options": options,
    }


def device(request):
    """Return the input_bindings device name for where these pages run."""
    where = platform(request.app.state)
    return ("ios" if TOUCHPAD else "android") if where == "phone" else where


@router.get("/controller")
def view(request: Request, pad: str = "xbox", message: str = "", error: str = ""):
    """Show the controller layout, guide and settings page."""
    from android_mods import read_switch, real_time_controls, real_time_path  # noqa: PLC0415 - deferred until controller page request

    real_time = bool(real_time_controls(request)) and read_switch(real_time_path())
    return templates.TemplateResponse(
        request,
        "controller.html",
        {
            **page(pad, read_settings(), *desktop(request)),
            "bindings": input_bindings.editor(conf_path(), device(request)),
            "message": message,
            "error": error,
            "real_time": real_time,
        },
    )


@router.post("/controller")
def save(
    request: Request,
    pad: str = Form("xbox"),
    gamepad: str | None = Form(None),
    cursor_speed: str = Form("normal"),
    dead_zone: str = Form("normal"),
    direct_buttons: str = Form("on"),
    walk_toggle: str = Form("on"),
    touchpad: str = Form("on"),
    ring_fade: str = Form("on"),
    native_movement: str | None = Form(None),
    bindings: str | None = Form(None),
):
    """Validate and save the submitted controller settings and bindings."""
    desktop(request)
    try:
        write_settings(
            bindings=bindings,
            device=device(request),
            cursor_speed=cursor_speed,
            dead_zone=dead_zone,
            direct_buttons=direct_buttons,
            walk_toggle=walk_toggle,
            touchpad=touchpad,
            ring_fade=ring_fade,
            native_movement=native_movement,
            gamepad=gamepad,
        )
    except Exception as exc:
        return redirect(pad, error=str(exc))
    return redirect(pad, message=bunker_text.t("pods.controller.saved"))


def desktop(request):
    """page()'s touchpad and keys for where this runs; no page at all on a desktop player without the controls."""
    where = platform(request.app.state)
    if where is None:
        raise HTTPException(status_code=404)
    # Windows reads the DualSense touchpad; Linux does not. A phone keeps its own answer (TOUCHPAD).
    return (None, False) if where == "phone" else (where == "windows", True)


def redirect(pad, **kwargs):
    """Redirect back to the controller page with the selected pad and message."""
    return RedirectResponse("/controller?" + urlencode({"pad": pad if pad in PADS else "xbox", **kwargs}), status_code=303)
