#!/usr/bin/env python3
"""Read the story scenes the game draws live into the table the Archive plays them from.

Record events (2d/ev), Dark Memories (2d/ec) and Recollections of Dusk (2d/lc) are not movies. Each part is a
Unity scene: a few pictures, and a timeline that shows and fades them, starts music and sounds, and stops at every
cue while the lines there are read. This writes those timelines to
android/app/src/main/python/archive/live_scenes.json: asset names, line keys, places and times only. The words,
pictures, voices and music stay in the player's own game files.

    python scripts/live_scenes.py <game files>                 # every story
    python scripts/live_scenes.py <game files> --only 010010   # look at one, without writing the table

Some Dark Memories chapters have their picture but only an empty timeline. They are written without cues, and the
Archive reads that chapter's lines over the picture. Particles, moving pictures and most post-processing are
left out; the script says what it skipped. Needs UnityPy.
"""

import argparse
import json
import re
import struct
import sys
import zlib
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from export_asset_images import bundle_root, unmask

OUT = Path(__file__).resolve().parents[1] / "android/app/src/main/python/archive/live_scenes.json"
KINDS = {"ev": "vid", "ec": "eid", "lc": "lid"}  # the scene's folder, and the kind of story its lines belong to
# What the game's camera shows, in Unity units (orthographic size 3.75 at 16:9), and a full picture's size.
VIEW = (13.333, 7.5)
PICTURE = (13.64, 10.24)
ALPHA, ENABLED, ACTIVE, WEIGHT = (zlib.crc32(name) for name in (b"m_Color.a", b"m_Enabled", b"m_IsActive", b"weight"))
GAME_OBJECT, TRANSFORM, SCRIPT, SPRITE_RENDERER = 1, 4, 114, 212
STOP, PLAY_ONCE_LOADED, PLAY, LEVELS = 0, 1, 2, 3  # BgmEmitter.playType; with no volume, each of them ends the music
NO_EXTRAPOLATION = 0
MONOCHROME = "ec_cmn_monochrome_pp01"
# How a material mixes a picture with what is behind it: Unity's (source, destination) factors.
BLENDS = {(5, 1): "add", (1, 1): "add", (2, 0): "multiply"}


def curves(clip):
    """What an AnimationClip changes: {(object path, attribute, component type): [(time, value)]}.

    Moves and turns have several numbers; only the first is kept, since they are reported and not played."""
    data, slots = clip["m_MuscleClip"]["m_Clip"]["data"], []
    for b in clip["m_ClipBindingConstant"]["genericBindings"]:
        width = {2: 4}.get(b["attribute"], 3) if b["typeID"] == TRANSFORM else 1
        slots += [(b["path"], b["attribute"], b["typeID"])] + [None] * (width - 1)
    found = defaultdict(dict)
    words = data["m_StreamedClip"]["data"]
    raw, at = struct.pack(f"<{len(words)}I", *words), 0
    while at + 8 <= len(raw):
        time, count = struct.unpack_from("<fi", raw, at)
        at += 8
        for _ in range(count):
            slot, *_, value = struct.unpack_from("<i4f", raw, at)
            at += 20
            if abs(time) < 1e6:  # the first and last frames sit at minus and plus infinity
                found[slot][round(time, 3)] = round(value, 3)
    first = data["m_StreamedClip"].get("curveCount", 1 + max(found, default=-1))
    dense = data.get("m_DenseClip", {})
    for i in range(dense.get("m_CurveCount", 0)):
        for frame in range(dense["m_FrameCount"]):
            time = dense["m_BeginTime"] + frame / dense["m_SampleRate"]
            found[first + i][round(time, 3)] = round(dense["m_SampleArray"][frame * dense["m_CurveCount"] + i], 3)
    first += dense.get("m_CurveCount", 0)
    for i, value in enumerate(data.get("m_ConstantClip", {}).get("data", [])):
        found[first + i][0.0] = round(value, 3)
    return {slots[i]: sorted(keys.items()) for i, keys in found.items() if i < len(slots) and slots[i]}


def fade(changes, path=0):
    """The opacity [(time, alpha)] in a clip's curves, for the sprite at a path; None when it has none.

    The game's own fades ease in and out between their keys, as the player does, so the keys are enough."""
    alpha, shown = changes.get((path, ALPHA, SPRITE_RENDERER)), changes.get((path, ENABLED, SPRITE_RENDERER))
    if not alpha:
        return shown
    return [(t, min(1, max(0, a)) * next((v for w, v in reversed(shown or []) if w <= t), 1)) for t, a in alpha]


def cut(keys, start):
    """A clip's keys from a time inside it on, as if it began there."""
    if not start:
        return keys
    value = keys[0][1]
    for (t, a), (u, b) in zip(keys, [*keys[1:], keys[-1]], strict=True):
        if t <= start:
            x = (start - t) / (u - t) if t < start < u else 0
            value = round(a + (b - a) * x * x * (3 - 2 * x), 3)
    return [(0, value), *((t - start, v) for t, v in keys if t > start)]


def placed(clips, before=None):
    """A value over the whole timeline, from the clips on one track: [(start, length, speed, keys)].

    It holds after each clip until the next. before is its value ahead of the first clip, when that is not simply
    the clip's own first value."""
    out = []
    for start, length, speed, keys in sorted(clips, key=lambda c: c[0]):
        begin = round(start, 2)
        held = out[-1][1] if out else before
        if held is not None and held != keys[0][1] and (out or begin > 0):
            out.append([begin, held])
        for time, value in keys:
            when = round(start + time / speed, 2)
            if when <= round(start + length, 2) + 0.01 and (not out or out[-1] != [when, value]):
                out.append([when, value])
    # Equal keys next to each other say nothing.
    return [k for i, k in enumerate(out) if not 0 < i < len(out) - 1 or not out[i - 1][1] == k[1] == out[i + 1][1]]


def on_times(keys, end):
    """When a switch that a clip turns on and off is on: [[start, stop]]."""
    spans, since = [], None
    for time, value in [*keys, (end, 0)]:
        if value >= 0.5 and since is None:
            since = time
        elif value < 0.5 and since is not None:
            spans += [[round(since, 2), round(time, 2)]] if time > since else []
            since = None
    return spans


class Bundles:
    """Opens the game's bundles, and finds the one an asset in another bundle points to.

    names is what other bundles call each of them: {Unity's name for the bundle: its path}."""

    def __init__(self, root, names=()):
        import UnityPy

        self.root, self.unity, self.names = root, UnityPy, dict(names)

    def open(self, path):
        name = path.relative_to(self.root).as_posix()
        return self.unity.load(unmask(path.read_bytes(), name))

    def named(self, path):
        return [(name.lower(), path) for file in self.open(path).files.values() for name in getattr(file, "files", ())]

    def target(self, source, pointer):
        """The bundle a PPtr leads to; None for Unity's own assets and bundles that were not looked at."""
        if not pointer["m_FileID"]:
            return None
        name = source.externals[pointer["m_FileID"] - 1].path.rsplit("/", 1)[-1].lower()
        return self.names.get(name)

    def read(self, source, pointer):
        """The asset another bundle's PPtr leads to, as a dict; None when it is not there."""
        if not (path := self.target(source, pointer)):
            return None
        return next((o.read_typetree() for o in self.open(path).objects if o.path_id == pointer["m_PathID"]), None)


class Scene:
    """One part: its objects, and what its timeline does to them."""

    def __init__(self, bundles, folder, skipped):
        self.bundles, self.folder, self.skipped = bundles, folder, skipped
        main = bundles.open(folder / f"{folder.name}.assetbundle")
        # The bundle holds the scene and a file of assets it shares, each with its own ids and list of other bundles.
        self.source = next(o.assets_file for o in main.objects if o.type.name == "PlayableDirector")
        self.parts = defaultdict(dict)
        for item in main.objects:
            if item.assets_file is self.source:
                self.parts[item.type.name][item.path_id] = item.read_typetree()
        if count := len(self.parts["ParticleSystem"]):
            self.skip("particles", count)
        self.objects = self.parts["GameObject"]
        transforms = self.parts["Transform"] | self.parts["RectTransform"]
        owner = {pid: t["m_GameObject"]["m_PathID"] for pid, t in transforms.items()}
        self.place = {owner[pid]: t for pid, t in transforms.items()}
        self.parent = {g: owner.get(t["m_Father"]["m_PathID"]) for g, t in self.place.items()}
        self.directors = {d["m_GameObject"]["m_PathID"]: d for d in self.parts["PlayableDirector"].values()}
        # An Animator is bound by its own id; everything else by its GameObject's.
        self.animated = {pid: a["m_GameObject"]["m_PathID"] for pid, a in self.parts["Animator"].items()}
        self.shown, self.moves, self.end = defaultdict(list), defaultdict(list), 0.0
        self.cues, self.music, self.sounds = [], [], []
        for g, director in self.directors.items():
            if self.objects[g]["m_Name"] == "timeline":
                self.play(director)

    def skip(self, what, count=1):
        self.skipped[self.folder.name, what] += count

    def play(self, director, offset=0.0):
        """Everything on a director's own timeline, and on the timelines it starts in turn."""
        path = self.bundles.target(self.source, director["m_PlayableAsset"])
        if not path:
            self.skip("a timeline that is not in the game files")
            return
        bundle = self.bundles.open(path)
        file = bundle.objects[0].assets_file
        read = {o.path_id: (o.type.name, o.read_typetree()) for o in bundle.objects}
        script = {pid: t["m_ClassName"] for pid, (kind, t) in read.items() if kind == "MonoScript"}
        clips = {pid: t for pid, (kind, t) in read.items() if kind == "AnimationClip"}
        assets = {pid: t for pid, (kind, t) in read.items() if kind == "MonoBehaviour"}
        bound = {b["key"]["m_PathID"]: b["value"]["m_PathID"] for b in director["m_SceneBindings"]}
        muted = {m["m_PathID"] for a in assets.values() if a.get("m_Muted") for m in a.get("m_Markers", {}).get("m_Objects", [])}
        named = dict(director["m_ExposedReferences"]["m_References"])

        def clip_of(pointer):
            return self.bundles.read(file, pointer) if pointer["m_FileID"] else clips.get(pointer["m_PathID"])

        for ident, asset in assets.items():
            kind = script.get(asset["m_Script"]["m_PathID"], "")
            if asset.get("m_Muted") or ident in muted:
                continue
            target = bound.get(ident, 0)
            spans = [(offset + c["m_Start"], c["m_Duration"], c["m_TimeScale"] or 1, c) for c in asset.get("m_Clips", [])]
            if kind.endswith("Track"):
                self.end = max([self.end, *(s + d for s, d, *_ in spans)])
            if kind == "ActivationTrack" and target in self.objects:
                self.shown[target] += [[round(s, 2), round(s + d, 2)] for s, d, *_ in spans]
            elif kind == "ControlTrack":
                for start, *_, clip in spans:
                    given = assets[clip["m_Asset"]["m_PathID"]]["sourceGameObject"]
                    started = self.directors.get(named.get(given["exposedName"], given["defaultValue"])["m_PathID"])
                    if started:
                        self.play(started, start)
                    else:
                        self.skip(f"control of {clip['m_DisplayName']}")
            elif kind == "AnimationTrack" and target in self.animated:
                moves = [(s, d, speed, clip_of(assets[c["m_Asset"]["m_PathID"]]["m_Clip"]), c) for s, d, speed, c in spans]
                if asset.get("m_InfiniteClip", {}).get("m_PathID"):
                    whole = clip_of(asset["m_InfiniteClip"])
                    moves.append((offset, whole["m_MuscleClip"]["m_StopTime"], 1, whole, {}))
                    self.end = max(self.end, offset + whole["m_MuscleClip"]["m_StopTime"])
                for start, length, speed, clip, track in moves:
                    if clip:
                        waits = track.get("m_PreExtrapolationMode") == NO_EXTRAPOLATION
                        changes = {what: cut(keys, track.get("m_ClipIn", 0)) for what, keys in curves(clip).items()}
                        self.moves[self.animated[target]].append((start, length, speed, changes, waits))
            elif kind.endswith("Emitter"):
                self.emit(kind, asset, round(offset + asset["m_Time"], 2), file)

    def emit(self, kind, asset, time, file):
        if kind == "TextEmitter":
            self.end = max(self.end, time)
            if asset["ScenarioKeys"]:
                self.cues.append([time, asset["ScenarioKeys"]])
        elif kind == "BgmEmitter" and asset["playType"] in (STOP, PLAY_ONCE_LOADED, PLAY, LEVELS):
            tracks = [asset["bgmIds"][f"_track{n}"] | {"level": round(asset[f"volumeTarget{n}"], 2)} for n in (1, 2)]
            heard = [[f"{x['_name']}_{x['_stem']}", x["level"]] for x in tracks if x["_name"] and x["level"]]
            fade = max(asset["fadeTime1"], asset["fadeTime2"])
            self.music.append([time, heard if asset["playType"] != STOP else [], round(fade, 1)])
        elif kind == "SeEmitter" and not asset["AudioClip"]["m_PathID"]:
            pass  # a signal left without a sound
        elif kind == "SeEmitter" and (path := self.bundles.target(file, asset["AudioClip"])):
            name = path.relative_to(self.bundles.root).as_posix()
            self.sounds.append([time, name, asset["Type"], round(asset["VolumeTarget"], 2), round(asset["FadeTime"], 1)])
        else:
            self.skip(kind)

    def above(self, game_object):
        while game_object in self.objects:
            yield game_object
            game_object = self.parent.get(game_object)

    def animation(self, game_object, pick, before):
        """What the timeline does to one object: through its own animation, or one recorded on an object above it."""
        names, out = [], None
        for g in self.above(game_object):
            path = zlib.crc32("/".join(names).encode())
            found = [(s, d, speed, keys, waits) for s, d, speed, changes, waits in self.moves.get(g, []) if (keys := pick(changes, path))]
            if found and out is None:
                out = placed([f[:4] for f in found], before if min(found, key=lambda f: f[0])[4] else None)
            names.insert(0, self.objects[g]["m_Name"])
        return out

    def grey(self):
        """How far the picture has lost its colour: the game's flashbacks are black and white."""
        for volume in self.parts["MonoBehaviour"].values():
            profile = volume.get("sharedProfile") and self.bundles.target(self.source, volume["sharedProfile"])
            game_object = volume["m_GameObject"]["m_PathID"]
            if not profile or profile.stem != MONOCHROME or not all(self.objects[g]["m_IsActive"] for g in self.above(game_object)):
                continue
            weight = volume["weight"] if volume["m_Enabled"] else 0
            keys = self.animation(game_object, lambda changes, path: changes.get((path, WEIGHT, SCRIPT)), weight)
            if keys or weight:
                return keys or [[0.0, round(weight, 2)]]
        return []

    def size(self, sprite):
        """A sprite's own size, in Unity units before scaling.

        m_Size only counts for a tiled or sliced sprite; for others it can be left over from another picture."""
        image = None if sprite["m_DrawMode"] else self.bundles.read(self.source, sprite["m_Sprite"])
        if image and "m_Rect" in image:
            return image["m_Rect"]["width"] / image["m_PixelsToUnits"], image["m_Rect"]["height"] / image["m_PixelsToUnits"]
        return sprite["m_Size"]["x"], sprite["m_Size"]["y"]

    def shaped(self, picture):
        """Whether a picture is more than one plain opaque colour, such as a gradient."""
        if not picture:
            return False
        image = next(o.read().image for o in self.bundles.open(picture).objects if o.type.name == "Texture2D").convert("RGBA")
        return any(low != high for low, high in image.getextrema()) or image.getextrema()[3][0] < 255

    def blend(self, sprite):
        """How it mixes: "add" for a glow, "multiply" for a shadow, None for an ordinary picture."""
        pointer = sprite["m_Materials"][0] if sprite["m_Materials"] else {"m_FileID": 0, "m_PathID": 0}
        material = self.bundles.read(self.source, pointer) if pointer["m_FileID"] else self.parts["Material"].get(pointer["m_PathID"])
        if not material:
            return None
        numbers = dict(material["m_SavedProperties"]["m_Floats"])
        named = "add" if material["m_Name"].endswith("_add") else None  # one shader of its own, without the numbers
        return BLENDS.get((numbers.get("_BlendSrc"), numbers.get("_BlendDst")), named)

    def flashes(self):
        """White over everything for a moment: a plain image on the screen, not a sprite in the scene."""
        out = []
        for image in self.parts["MonoBehaviour"].values():
            game_object = image["m_GameObject"]["m_PathID"]
            if "m_Color" in image and self.objects[game_object]["m_Name"] == "ev_whiteout":
                keys = self.animation(game_object, lambda changes, path: changes.get((path, ALPHA, SCRIPT)), None)
                if keys and all(self.objects[g]["m_IsActive"] for g in self.above(game_object)):
                    out.append(((float("inf"), 0, 0), {"on": [[0.0, round(self.end, 2)]], "white": True, "fade": keys}))
        return out

    def layers(self):
        out, still = self.flashes(), {TRANSFORM: "a move", SCRIPT: "a changing effect"}
        for g, moves in self.moves.items():
            for what in {still.get(k[2], "a change") for *_, changes, _ in moves for k in changes if k[1:] not in PLAYED}:
                self.skip(f"{what} of {self.objects[g]['m_Name']}")
        for sprite in self.parts["SpriteRenderer"].values():
            game_object = sprite["m_GameObject"]["m_PathID"]
            line = list(self.above(game_object))
            names = [self.objects[g]["m_Name"] for g in line]
            if "ev_common_effect" in names:
                continue  # the film noise and the 80% black behind the words, the same in every scene
            colour = sprite["m_Color"]
            alpha = round(colour["a"], 2)
            keys = self.animation(game_object, fade, alpha if sprite["m_Enabled"] else 0)
            spans, visible = [[0.0, round(self.end, 2)]], bool(keys) or bool(sprite["m_Enabled"] and alpha)
            for g in line:
                switched = self.animation(g, lambda changes, path: changes.get((path, ACTIVE, GAME_OBJECT)), None)
                if g in self.shown or switched:
                    for on in filter(None, (self.shown.get(g), switched and on_times(switched, self.end))):
                        spans = [[max(a, c), min(b, d)] for a, b in spans for c, d in sorted(on) if max(a, c) < min(b, d)]
                else:
                    visible = visible and self.objects[g]["m_IsActive"]
            if not visible or not spans or (keys and not any(value for _, value in keys)):
                continue
            x, y, z, wide, high = 0.0, 0.0, 0.0, 1.0, 1.0
            for g in line:
                p, s = self.place[g]["m_LocalPosition"], self.place[g]["m_LocalScale"]
                x, y, z = x * s["x"] + p["x"], y * s["y"] + p["y"], z * s["z"] + p["z"]
                wide, high = wide * s["x"], high * s["y"]
            size = [round(own * scale, 3) for own, scale in zip(self.size(sprite), (wide, high), strict=True)]
            picture = self.bundles.target(self.source, sprite["m_Sprite"])
            shade = {round(colour[c], 2) for c in "rgb"}
            covers = all(abs(at) + view / 2 <= own / 2 for at, view, own in zip((x, y), VIEW, size, strict=True))
            if shade == {0} and (not covers or self.shaped(picture)):
                self.skip(f"the shading of {names[0]}")  # drawn by shaders of its own
                continue
            if covers and (shade == {0} or (shade == {1} and not picture)):
                layer = {"on": spans} | ({"white": True} if shade == {1} else {})
            elif picture and picture.parent.name == "texture":
                layer = {"art": picture.relative_to(self.bundles.root).as_posix(), "on": spans}
                if max(abs(x), abs(y), abs(size[0] - PICTURE[0]), abs(size[1] - PICTURE[1])) > 0.02:
                    layer["at"] = [round(v, 3) for v in (x, y, *size)]
                if blend := self.blend(sprite):
                    layer["blend"] = blend
            else:
                self.skip(f"sprite {names[0]}")
                continue
            if keys:
                layer["fade"] = keys
            elif alpha < 1:
                layer["fade"] = [[0.0, alpha]]
            out.append(((sprite["m_SortingLayer"], sprite["m_SortingOrder"], -z), layer))
        out.sort(key=lambda x: x[0])
        return [layer for _, layer in out]


PLAYED = {(ALPHA, SPRITE_RENDERER), (ENABLED, SPRITE_RENDERER), (ACTIVE, GAME_OBJECT), (WEIGHT, SCRIPT), (ALPHA, SCRIPT)}


def read_scene(bundles, folder, skipped):
    """One part as the player wants it: layers from back to front, cues, music, sounds."""
    scene = Scene(bundles, folder, skipped)
    out = {"part": folder.name, "end": round(scene.end, 2), "layers": scene.layers(), "cues": sorted(scene.cues)}
    for name, value in (("music", scene.music), ("sounds", scene.sounds), ("grey", scene.grey())):
        if value:
            out[name] = sorted(value, key=lambda v: v[0])
    return out


def names_in(root, paths):
    """What other bundles call these ones. Runs in a process of its own, as read_story does."""
    bundles = Bundles(root)
    return [found for path in paths for found in bundles.named(path)]


def read_story(root, names, folders):
    """The parts of one story, and what was left out of them."""
    bundles, skipped = Bundles(root, names), defaultdict(int)
    return [read_scene(bundles, folder, skipped) for folder in folders], dict(skipped)


def grouped(names):
    """The folders of each story, in order: an event is ev and six digits, a character's story ec or lc and six."""
    stories = defaultdict(list)
    for name in sorted(names):
        if re.fullmatch(r"ev\d{10}|[el]c\d{8}", name):
            stories[name[:8]].append(name)
    return stories


def named(stories):
    """{"vid/010010": parts}: the story each group of scenes tells, by the lines it reads.

    A part whose timeline reads another story's lines (a copy the game never finished) loses its cues."""
    said, people, taken = {}, {}, {}
    for story, parts in stories.items():
        found, heard = Counter(), set()
        for cue in (cue for part in parts for cue in part["cues"]):
            cue[1] = [key for key in cue[1] if not (key in heard or heard.add(key))]  # one event reads two lines twice
            for key in cue[1]:
                if taken.setdefault(key, story) == story:
                    found[key.split("_")[1]] += 1
        if story.startswith("ev"):
            said[story] = story[2:]
        elif found:
            said[story] = found.most_common(1)[0][0]
            people.setdefault(story[2:5], said[story])
    out = {}
    for story, parts in stories.items():
        kind = KINDS[story[:2]]
        # A Dark Memory without a single line still has its owner: the same number as in their Recollection.
        group = said.get(story) or people.get(story[2:5], story)
        prefix = f"{kind}_{group}_"
        for part in parts:
            if not any(key.lower().startswith(prefix) for _, keys in part["cues"] for key in keys):
                del part["cues"]
        out[f"{kind}/{group}"] = parts
    return dict(sorted(out.items()))


def written(table):
    rows = ",\n".join(
        f" {json.dumps(name)}: [\n" + ",\n".join("  " + json.dumps(p, separators=(",", ":")) for p in parts) + "\n ]"
        for name, parts in table.items()
    )
    return "{\n" + rows + "\n}\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", type=Path, help="the extracted game files (revisions/0 or its assetbundle folder)")
    parser.add_argument("--only", nargs="+", metavar="SCENE", help="print these alone: the start of the scene's number, such as 010010")
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--jobs", type=int, default=8)
    args = parser.parse_args()
    root = bundle_root(args.source)
    stories = grouped(d.name for kind in KINDS for d in (root / "2d" / kind).iterdir())
    if args.only:
        stories = {k: v for k, v in stories.items() if k[2:].startswith(tuple(args.only))}
    folders = [[root / "2d" / name[:2] / name for name in names] for names in stories.values()]
    skipped = {}
    # Everything a scene points to: pictures and timelines (also another scene's), music and sounds.
    paths = sorted(p for f in ("2d/ev", "2d/ec", "2d/lc", "audio/bgm", "audio/gamese") for p in (root / f).rglob("*.assetbundle"))
    with ProcessPoolExecutor(args.jobs) as pool:
        pieces = [paths[n :: args.jobs * 4] for n in range(args.jobs * 4)]
        names = dict(pair for found in pool.map(names_in, [root] * len(pieces), pieces) for pair in found)
        found = list(pool.map(read_story, [root] * len(folders), [names] * len(folders), folders))
    for _, left in found:
        skipped |= left
    table = named({story: parts for story, (parts, _) in zip(stories, found, strict=True)})
    for (part, what), count in sorted(skipped.items()):
        print(f"{part}: left out {what}" + (f" x{count}" if count > 1 else ""))
    if args.only:
        print(written(table))
        return
    args.out.write_text(written(table), encoding="utf-8", newline="\n")
    print(f"{args.out}: {len(table)} stories, {sum(map(len, table.values()))} parts")


if __name__ == "__main__":
    sys.exit(main())
