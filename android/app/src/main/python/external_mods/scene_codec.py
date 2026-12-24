"""RCS3, RCS4 and RCS5 extensions to the original scene index. The corresponding reader lives in host/."""

import struct

from .formula import compile_formula


def extension(out, menu, campaigns, word, text, formulas=False, articulated=False):
    """Append the campaign, scene, widget and level extension records to the scene index."""

    def real(*values):
        out.extend(struct.pack("<" + "f" * len(values), *values))

    def signed(n):
        out.extend(struct.pack("<i", n))

    def color(value):
        raw = value.removeprefix("#")
        out.extend(bytes.fromhex(raw + "ff" if len(raw) == 6 else raw))

    def flag(b):
        word(int(bool(b)))

    def records(items):
        word(len(items))
        return items

    def enum(value, labels):
        word(labels.split().index(value))

    for *_, slot, direct in menu:
        word(("both", "subquests", "menu").index(slot) + (3 if direct else 0))

    for mod, keys in records(campaigns):
        c = mod["campaign"]
        assets = mod["assets"]
        var = {name: i for i, name in enumerate([*c["variables"], *c["inputs"]])}
        action = {name: i for i, name in enumerate(c["actions"])}
        model = {name: i for i, name in enumerate(c["models"])}

        def formula(source, var=var):
            for value in records(compile_formula(source, var) if source else []):
                word(value)

        def conditions(tests, var=var):
            for key, test in records(tests.items()):
                word(var[key])
                if isinstance(test, dict):
                    signed(test["min"])
                    signed(test["max"])
                else:
                    signed(test)
                    signed(test)

        def target(key, keys=keys):
            word(keys[key] + 1 if key else 0)

        text(mod["id"])
        text(assets.get(c["cover"], ""))
        word(c["revision"])
        out.extend(struct.pack("<q", c.get("since", 0)))
        word(min(keys.values()))
        word(len(keys))
        for group in ("variables", "inputs"):
            for key, value in records(c[group].items()):
                text(key)
                signed(value)
        for item in records(c["actions"].values()):
            conditions(item["when"])
            for kind in ("set", "add"):
                for key, n in records(item[kind].items()):
                    word(var[key])
                    signed(n)
            if formulas:
                formula(item.get("guard"))
                for key, expr in records(item.get("calc", {}).items()):
                    word(var[key])
                    formula(expr)
                for call in records(item.get("run", [])):
                    word(action[call])
            target(item["goto"])
            flag(item["suspend"])
            flag(item["finish"])
            battle = item["battle"]
            flag(battle)
            if battle:
                word(battle["chapter"])
                word(battle["quest"])
                text(battle["title"] or "")
        for event in records(c["events"]):
            enum(event["on"], "begin enter choice questStart victory defeat retreat")
            target(event["scene"])
            target(event["target"])
            word(event["quest"] or 0)
            word(action[event["action"]])
        for parts in records(c["models"].values()):
            joints = {p["id"]: n + 1 for n, p in enumerate(parts) if p.get("id")}
            for p in records(parts):
                enum(p["shape"], "box cylinder cone orb mesh")
                real(*p["at"], *p["size"], *p["rotate"])
                color(p["color"])
                flag(p["lit"])
                enum(p["motion"], "still bob spin step swing")
                real(p["amount"], p["rate"])
                for xyz in records(p["vertices"]):
                    real(*xyz)
                for tri in records(p["faces"]):
                    for index in tri:
                        word(index)
                if articulated:
                    word(joints.get(p.get("parent"), 0))
                    real(*p.get("pivot", (0, 0, 0)))
                    enum(p.get("cycle", "time"), "time distance idle")
                    for keyframe in records(p.get("frames", [])):
                        real(keyframe["phase"], *keyframe["at"], *keyframe["rotate"])
                    texture = p.get("texture")
                    text(assets[texture] if texture else "")
                    if texture:
                        for uv in p["uv"]:
                            real(*uv)

        for name, scene in mod["scenes"].items():
            text(name)
            flag(scene["layout"] == "custom")
            for timer in records(scene["timers"]):
                word(timer["afterMs"])
                flag(timer["repeat"])
                word(action[timer["action"]])
            for w in records(scene["widgets"]):
                kind = w["type"]
                enum(kind, "panel label image meter button")
                for value in w["rect"]:
                    word(value)
                color(w["color"] or ("#262928df" if kind == "panel" else "#ebe9df"))
                color(w["background"] or ("#262928df" if kind in ("button", "meter") else "#00000000"))
                word(w["size"])
                enum(w["align"], "left center right")
                text(w["text"])
                text(assets.get(w["image"], ""))
                word(var[w["value"]] + 1 if w["value"] else 0)
                word(w["max"])
                word(action[w["action"]] + 1 if w["action"] else 0)
                word(w["bind"] or 0)
                conditions(w["when"])
            level = scene["level"]
            flag(level)
            if not level:
                continue
            real(*level["bounds"], *level["spawn"])
            word(model[level["player"]])
            real(level["speed"], level["shadow"])
            color(level["sky"])
            color(level["fog"])
            for blocker in records(level["blockers"]):
                real(*blocker)
            for cam in records(level["cameras"]):
                real(cam["yaw"], cam["pitch"], cam["span"], cam["ease"])
                flag(cam["target"])
                if cam["target"]:
                    real(*cam["target"])
                conditions(cam["when"])
            for a in records(level["actors"]):
                text(a["id"] or "")
                word(model[a["model"]])
                real(*a["at"], a["yaw"], a["scale"], a["speed"], a["shadow"])
                conditions(a["when"])
                for p in records(a["path"]):
                    real(*p)
                for order in records(a["orders"]):
                    enum(order["move"], "hold follow patrol flee")
                    real(order["distance"], order["radius"])
                    word(order["intervalMs"])
                    word(action[order["action"]] + 1 if order["action"] else 0)
                    conditions(order["when"])
            for trigger in records(level["triggers"]):
                real(*trigger["at"], trigger["radius"])
                text(trigger["label"] or "")
                word(action[trigger["action"]])
                conditions(trigger["when"])
