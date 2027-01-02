"""Controller, keyboard and mouse layout for the local player and each remote platform.

A slot is the default input handled by the player, independent of display names.
1..15 are controller_rules.h buttons (15 is D-pad down). Keys are Unity KeyCode
plus 32. Only differences are stored, so existing controller.conf files work.
The mouse is stored the other way round: each of its inputs names the key slot
of the action it does on that screen, or 0.
"""

import json

PADS = ("", "x", "y", "b", "lb", "rb", "lt", "rt", "l3", "r3", "menu", "dpad_up", "dpad_right", "a", "dpad_left", "dpad_down")
KEYS = {
    **{chr(c).upper(): c for c in range(97, 123)},
    **{str(n): 48 + n for n in range(10)},
    "Enter": 13,
    "Tab": 9,
    "Space": 32,
    "Shift": 304,
    "PgUp": 280,
    "PgDn": 281,
    **{f"F{n}": 281 + n for n in (1, 2, 3, 4, 5, 7, 8, 10, 12)},
}
# This order is shared with control_bindings.h.
SCREENS = ("field", "battle", "menus", "realtime", "camera")
MOVE = (("forward", 0, "W"), ("moveLeft", 0, "A"), ("backward", 0, "S"), ("moveRight", 0, "D"))
SKILLS = (("weapon1", 1, "1"), ("weapon2", 2, "2"), ("skill3", 7, "3"), ("companion", 6, "4"))
PARTY = (("previousAlly", 4, "Q"), ("nextAlly", 5, "E"), ("target", 9, "T"))
BATTLE = (("auto", 11, "F"), ("speed", 12, "G"), ("battleMenu", 10, "M"))
FIELD = (
    ("use", 13, "Enter"),
    ("autoRun", 1, "R"),
    ("toggleWalk", 8, "Tab"),
    ("holdWalk", 0, "Shift"),
    ("menu", 10, "M"),
    ("skip", 2, "Space"),
    *MOVE,
    ("pause", 0, "P"),  # Windows and Linux only (layout)
)
ACTIONS = {
    "field": FIELD,
    "battle": (*PARTY, *SKILLS, *BATTLE, ("confirm", 13, "Enter")),
    "menus": (
        ("prevTab", 4, "Q"),
        ("nextTab", 5, "E"),
        ("menu", 10, "M"),
        ("confirm", 13, "Enter"),
        ("skip", 2, "Space"),
        ("scrollUp", 11, "PgUp"),
        ("scrollDown", 15, "PgDn"),
    ),
    "realtime": (
        ("attack", 1, "J"),
        ("dodge", 3, "K"),
        *PARTY,
        ("weapon1", 14, "1"),
        *SKILLS[1:],
        *BATTLE,
        ("confirm", 13, "Enter"),
        ("cameraStyle", 15, "C"),
        *MOVE,
    ),
    "camera": (("turn", 1, "F7"), ("fixed", 2, "F8"), ("ascend", 7, "E"), ("descend", 6, "Q"), ("faster", 13, "Shift"), *MOVE),
}
# In Unity's order of the buttons, as in control_bindings.h.
MOUSE = ("left", "mouseRight", "mouseMiddle", "mouseBack", "mouseForward", "wheelUp", "wheelDown")
MOUSE_DEFAULTS = {"realtime": {"left": "attack", "mouseRight": "dodge"}}


def default_key(platform, scope, action, key):
    """On a computer the field's own key for Use is E. Enter, its key on the phones, still confirms there."""
    return "E" if platform in ("windows", "linux") and (scope, action) == ("field", "use") else key


def mouse_inputs(scope):
    """Number the mouse inputs that can have an action on this screen (cb_mouse_valid in control_bindings.h)."""
    if scope == "camera":
        return [2, 3, 4]  # the right button looks around and the wheel changes the speed
    return list(range(0 if scope == "realtime" else 1, len(MOUSE)))  # elsewhere the left button taps


def mouse(rows):
    """Describe what the mouse's buttons and wheel can do on each screen: any action but a step."""
    moves = {action for action, _, _ in MOVE}
    actions = {scope: {row[0]: row[2] for row in rows[scope] if row[0] not in moves} for scope in SCREENS}
    return {
        "names": MOUSE,
        "inputs": {scope: mouse_inputs(scope) for scope in SCREENS},
        "defaults": {scope: [actions[scope].get(MOUSE_DEFAULTS.get(scope, {}).get(name), 0) for name in MOUSE] for scope in SCREENS},
        "actions": {scope: list(actions[scope].values()) for scope in SCREENS},
    }


def layout(platform):
    """Build the editable rows, allowed inputs, and labels for the platform's controls."""
    rows, allowed = {}, {}
    for scope in SCREENS:
        items = []
        for action, pad, key in ACTIONS[scope]:
            if action == "pause" and platform not in ("windows", "linux"):
                continue  # only the computers' players pause the story
            items.append([action, pad, KEYS[default_key(platform, scope, action, key)] + 32])
        rows[scope] = items
        # The launcher, Back, movement D-pad, free-camera chord and system
        # hotkeys are escape routes or gestures rather than action buttons.
        buttons = set(range(1, 16))
        if scope != "realtime":
            buttons.discard(3)
        if scope == "field":
            buttons.difference_update((11, 12, 14, 15))
        if scope == "menus":
            buttons.difference_update((12, 14))
        if scope == "camera":
            buttons.difference_update((5, 8, 9))
        keys = set(KEYS)
        if scope == "realtime":
            keys.difference_update("5678")  # external techniques
        if scope == "camera":
            keys.discard("Space")  # also raises the camera on desktop
        allowed[scope] = [sorted(buttons), sorted(KEYS[k] + 32 for k in keys)]
    data = {
        "rows": rows,
        "allowed": allowed,
        "screens": SCREENS,
        "pads": PADS,
        "keys": {v + 32: k for k, v in KEYS.items()},
        "platform": platform,
    }
    if platform in ("windows", "linux"):
        data["mouse"] = mouse(rows)
    return data


def validate(changes, platform):
    """Validate submitted binding changes against the platform layout."""
    if not isinstance(changes, dict):
        raise TypeError("Invalid bindings")
    data = layout(platform)
    remaining = changes.copy()
    result = {}
    for index, scope in enumerate(SCREENS):
        for col, allowed in enumerate(data["allowed"][scope], 1):
            seen = set()
            for row in data["rows"][scope]:
                slot = row[col]
                if not slot:
                    continue
                name = f"bind.{index}.{slot}"
                value = remaining.pop(name, slot)
                if type(value) is not int or value not in allowed or value in seen:
                    raise ValueError("Invalid or duplicate binding")
                seen.add(value)
                if value != slot:
                    result[name] = value
        if "mouse" in data:
            clicks = {key: data["mouse"][key][scope] for key in ("inputs", "defaults", "actions")}
            seen = set()
            for button in clicks["inputs"]:
                name, slot = f"mouse.{index}.{button}", clicks["defaults"][button]
                value = remaining.pop(name, slot)
                if type(value) is not int or (value and value not in clicks["actions"]) or value in seen:
                    raise ValueError("Invalid or duplicate binding")
                if value:
                    seen.add(value)
                if value != slot:
                    result[name] = value
    if remaining:
        raise ValueError("Unknown binding")
    return result


def make_room(changes, scope, code):
    """Give an action newer than the saved layout the first input left over when its own already does something else."""
    name = f"bind.{scope}.{code}"
    if name in changes:
        return
    slot = code
    while taken := next((n for n, value in changes.items() if n.startswith(f"bind.{scope}.") and value == slot), None):
        slot = int(taken.rsplit(".", 1)[1])
    if slot != code:
        changes[name] = slot


def carry_over(changes, platform):
    """Keep what was saved before an action was added or its default key changed."""
    for code in (PADS.index("dpad_down"), KEYS["C"] + 32):  # before real-time battles had camera styles
        make_room(changes, SCREENS.index("realtime"), code)
    # On a computer Enter was the field's key for Use.
    enter, use = f"bind.0.{KEYS['Enter'] + 32}", KEYS[default_key(platform, "field", "use", "Enter")] + 32
    if enter == f"bind.0.{use}":
        return
    if enter in changes:
        changes.setdefault(f"bind.0.{use}", changes.pop(enter))
    elif use in [value for name, value in changes.items() if name.startswith("bind.0.")]:
        changes.setdefault(f"bind.0.{use}", KEYS["Enter"] + 32)  # E already does something else
    make_room(changes, SCREENS.index("field"), KEYS["P"] + 32)  # before the story could be paused


def read(path, platform):
    """Read saved binding changes from the configuration file, ignoring unreadable data."""
    try:
        changes = {}
        for line in path.read_text(encoding="utf-8").splitlines():
            name, sep, value = line.partition("=")
            if sep and name.startswith(("bind.", "mouse.")):
                changes[name] = int(value)
        carry_over(changes, platform)
        return validate(changes, platform)
    except (OSError, ValueError):
        return {}


def editor(path, platform):
    """Return the controller editor layout with its saved binding changes."""
    return {**layout(platform), "changes": read(path, platform)}


def serialize(path, submitted, platform):
    """Serialize submitted or saved binding changes for the configuration file."""
    if submitted is None:
        bindings = read(path, platform)  # old settings form
    elif not isinstance(submitted, str) or len(submitted) > 4096:
        raise ValueError("Invalid bindings")
    else:
        bindings = validate(json.loads(submitted), platform)
    return "".join(f"{name}={value}\n" for name, value in bindings.items())
