"""Re-derive the Japanese iOS game's addresses (ios/python/ios_region_map.py) from private inputs.

Each input directory holds UnityFramework and global-metadata.dat from a decrypted
3.7.1 IPA, and Il2CppDumper's dump/script.json for them. No IPAs, dumps or game data
belong in Git.

Every place Bunker (ios/python: text_buffer, scroll_snap, remain_days, gimmick_capacity,
guerrilla_unlock, Adjust) or lunar-scripts' ios/patch_ipa.py changes in the Global game
is found in the Japanese game by method name AND full signature, at the same place in
the method. The two methods must be the same length with the same branches; other
differences (addresses, page offsets, constants) are listed. Where the Japanese word
differs, its own original is kept; a branch or call in a replacement is aimed at the
Japanese copy of its target. Native code (Adjust, Unity's manager table) is found by
Objective-C metadata or by its instructions, il2cpp_init by its export.

    uv run python ios/tools/derive_ios_regions.py --global-dir /private/global --jp-dir /private/jp
"""
import argparse
import bisect
import importlib.util
import json
from pathlib import Path
import re
import struct
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ios/python"))
import gimmick_capacity  # noqa: E402
import guerrilla_unlock  # noqa: E402
import remain_days  # noqa: E402
import scroll_snap  # noqa: E402
import text_buffer  # noqa: E402
from bunker_ios_update import ADJUST_SITES  # noqa: E402

spec = importlib.util.spec_from_file_location("patch_ipa", ROOT / "upstream/lunar-scripts/ios/patch_ipa.py")
upstream = importlib.util.module_from_spec(spec)
spec.loader.exec_module(upstream)

# lunar-scripts' port overrides, written by its main() for a port other than 443.
UPSTREAM_PORTS = {0x289DFF4: "port:w2", 0x1C1A8F4: "port:w20"}
NOP = 0xD503201F


def word(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


def is_branch26(w):
    return w & 0x7C000000 == 0x14000000  # b, bl


def is_cond_branch(w):
    return (w & 0xFF000010 == 0x54000000 or w & 0x7E000000 in (0x34000000, 0x36000000))  # b.cond, cb(n)z, tb(n)z


def branch_target(at, w):
    delta = (w & 0x3FFFFFF) << 2
    return at + (delta - (1 << 28) if delta & (1 << 27) else delta)


def aim(at, w, target):
    return (w & 0xFC000000) | (((target - at) >> 2) & 0x3FFFFFF)


class Game:
    def __init__(self, folder):
        self.data = (folder / "UnityFramework").read_bytes()
        methods = [m for m in json.loads((folder / "dump/script.json").read_text())["ScriptMethod"] if m["Address"]]
        self.methods = sorted(methods, key=lambda m: m["Address"])
        self.starts = [m["Address"] for m in self.methods]
        self.by_signature = {}
        self.by_name = {}
        for m in self.methods:
            self.by_signature.setdefault(signature(m), []).append(m)
            self.by_name.setdefault(m["Name"], []).append(m)

    def method(self, at):
        i = bisect.bisect_right(self.starts, at) - 1
        end = self.starts[i + 1] if i + 1 < len(self.starts) else at + 4
        return self.methods[i], end - self.starts[i]

    def named(self, name):
        found, = self.by_name[name]
        return found["Address"]


def signature(m):
    return m["Name"], re.sub(r"MethodInfo_[0-9A-F]+", "MethodInfo", m["Signature"])


def masked(data, start, length):
    """The method's words with addresses taken out: branch and call targets, adrp/adr pages,
    literal loads, and the page offsets of loads, stores and adds from an adrp's register."""
    pages, out = set(), []
    for at in range(start, start + length, 4):
        w = word(data, at)
        rd, rn = w & 31, (w >> 5) & 31
        if is_branch26(w):
            out.append(w & 0xFC000000)
            continue
        if w & 0x1F000000 == 0x10000000:  # adrp, adr
            pages.add(rd)
            out.append(w & 0x9F00001F)
            continue
        if w & 0x3B000000 == 0x18000000:  # ldr (literal)
            out.append(w & 0xFF00001F)
            continue
        if (w & 0x3B000000 == 0x39000000 or w & 0x7F800000 == 0x11000000) and rn in pages:
            out.append(w & 0xFFC003FF)  # ldr/str (unsigned offset), add (immediate) from a page
            if w & 0x7F800000 == 0x11000000:
                pages.add(rd)
            continue
        pages.discard(rd)
        out.append(w)
    return out


class Mapper:
    def __init__(self, g, j):
        self.g, self.j, self.checked, self.same, self.notes = g, j, {}, set(), []

    def __call__(self, at):
        """The Japanese address of the Global game's code at `at`."""
        m, length = self.g.method(at)
        found = self.j.by_signature.get(signature(m), [])
        if len(found) != 1:
            raise SystemExit(f"{m['Name']}: {len(found)} methods of that signature in the Japanese game")
        jm, jlength = self.j.method(found[0]["Address"])
        if m["Address"] not in self.checked:
            if length != jlength:
                raise SystemExit(f"{m['Name']}: {length:#x} bytes in Global, {jlength:#x} in Japanese")
            gw, jw = masked(self.g.data, m["Address"], length), masked(self.j.data, jm["Address"], length)
            for i, (a, b) in enumerate(zip(gw, jw)):
                if a == b:
                    self.same.add(m["Address"] + 4 * i)
                else:
                    if is_cond_branch(a) or is_cond_branch(b):
                        raise SystemExit(f"{m['Name']}+{4 * i:#x}: branches differ ({a:08x}, {b:08x})")
                    self.notes.append(f"{m['Name']}+{4 * i:#x}: {a:08x} in Global, {b:08x} in Japanese")
            self.checked[m["Address"]] = jm["Address"]
        return jm["Address"] + at - m["Address"]

    def site(self, at, original, patched):
        """(Japanese offset, original, patched) for a Global word site."""
        b = self(at)
        if original == patched:  # a word an earlier change has made (lunar-scripts' "ret"): only its place
            return b, original, patched
        if word(self.g.data, at) != original:
            raise SystemExit(f"Global game: {at:#x} is {word(self.g.data, at):08x}, not {original:08x}")
        jp_original = word(self.j.data, b)
        if is_branch26(patched):
            jp_patched = aim(b, patched, self(branch_target(at, patched)))
        elif jp_original != original and at not in self.same:
            raise SystemExit(f"{at:#x}: the Japanese game has {jp_original:08x} for {original:08x}; derive its change by hand")
        else:  # the same instruction, or the same one at another address that the change replaces whole
            jp_patched = patched
        return b, jp_original, jp_patched


def objc_method(data, cls, selector, class_method=True):
    """The address of +[cls selector] (or -[...]) from the Objective-C class list."""
    segments, sections = [], {}
    count = word(data, 16)
    at = 32
    for _ in range(count):
        cmd, size = struct.unpack_from("<II", data, at)
        if cmd == 0x19:
            vm, vmsize, fileoff = struct.unpack_from("<QQQ", data, at + 24)
            segments.append((vm, vmsize, fileoff))
            for i in range(word(data, at + 64)):
                s = at + 72 + 80 * i
                sections[data[s:s + 16].rstrip(b"\0").decode()] = struct.unpack_from("<QQ", data, s + 32)
        at += size

    def offset(vm):
        for start, length, fileoff in segments:
            if start <= vm < start + length:
                return fileoff + vm - start
        raise ValueError(hex(vm))

    def pointer(vm):
        p = struct.unpack_from("<Q", data, offset(vm))[0]
        return None if p >> 63 else p & 0xFFFFFFFFF  # a chained rebase's target

    def text(vm):
        o = offset(vm)
        return data[o:data.index(b"\0", o)].decode()

    start, length = sections["__objc_classlist"]
    found = []
    for i in range(length // 8):
        c = pointer(start + 8 * i)
        if c is None:
            continue
        target = pointer(c) if class_method else c
        ro = pointer(target + 32) & ~7
        if text(pointer(ro + 24)) != cls or not pointer(ro + 32):
            continue
        methods = pointer(ro + 32)
        flags, n = struct.unpack_from("<II", data, offset(methods))
        for k in range(n):
            e = methods + 8 + k * (flags & 0xFFFC)
            if flags & 0x80000000:  # relative method list
                name, _, imp = struct.unpack_from("<iii", data, offset(e))
                if text(pointer(e + name)) == selector:
                    found.append(e + 8 + imp)
            else:
                name, _, imp = struct.unpack_from("<QQQ", data, offset(e))
                if text(name & 0xFFFFFFFFF) == selector:
                    found.append(imp & 0xFFFFFFFFF)
    only, = found
    return offset(only)


def managers(data, add=0x9124C108):
    """Unity's GetManagerFromContext (adrp x8; add x8, x8, #0x930; ldr x0, [x8, w0, sxtw #3]; ret)
    and its neighbours that read the same table: [(address of the ldr, the table)]. LunarDisplay.m
    checks the first one's ldr and reads the table."""
    hits = []
    for at in range(0, len(data) - 16, 4):
        if data[at + 8:at + 16] != b"\x00\xd9\x60\xf8\xc0\x03\x5f\xd6":
            continue
        adrp = word(data, at)
        if adrp & 0x9F00001F == 0x90000008 and word(data, at + 4) == add:
            page = ((adrp >> 29 & 3) | (adrp >> 5 & 0x7FFFF) << 2) << 12
            if page & (1 << 32):
                page -= 1 << 33
            hits.append((at + 8, (at & ~0xFFF) + page + (add >> 10 & 0xFFF)))
    if not hits or len({table for _, table in hits}) != 1:
        raise SystemExit(f"Unity's manager table: {[(hex(a), hex(t)) for a, t in hits]}")
    return hits


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--global-dir", type=Path, required=True)
    p.add_argument("--jp-dir", type=Path, required=True)
    p.add_argument("--output", type=Path, default=ROOT / "ios/python/ios_region_map.py")
    args = p.parse_args()
    g, j = Game(args.global_dir), Game(args.jp_dir)
    to_jp = Mapper(g, j)

    # Bunker's own sites: a map of Global offsets, with the Japanese words where they differ.
    offsets, originals, patched = {}, {}, {}
    sites = (text_buffer.SITES + scroll_snap.SITES + remain_days.SITES + gimmick_capacity.SITES
             + guerrilla_unlock.SITES)
    for at, original, new in sites:
        b, jp_original, jp_patched = to_jp.site(at, original, new)
        offsets[at] = b
        if jp_original != original:
            originals[at] = jp_original
        if jp_patched != new:
            patched[at] = jp_patched
    (adjust, adjust_original, adjust_patched), = ADJUST_SITES
    if objc_method(g.data, "Adjust", "appDidLaunch:") != adjust:
        raise SystemExit("Global game: +[Adjust appDidLaunch:] is not at ADJUST_SITES")
    offsets[adjust] = objc_method(j.data, "Adjust", "appDidLaunch:")
    if word(j.data, offsets[adjust]) != adjust_original:
        raise SystemExit("Japanese game: +[Adjust appDidLaunch:] starts differently")

    # lunar-scripts' changes, for the Japanese game: each checked against its original bytes.
    game = []
    for patch in upstream.IL2CPP_PATCHES:
        at, new = patch["rva"], patch["bytes"]
        if patch["name"] == "NetworkConfig.get_ServerPort":
            continue
        b = to_jp(at)
        words = [struct.unpack_from("<I", new, i)[0] for i in range(0, len(new), 4)]
        jp_words = []
        for i, w in enumerate(words):
            here = to_jp.site(at + 4 * i, word(g.data, at + 4 * i), w)
            jp_words.append(here[2])
        game.append((patch["name"], b, j.data[b:b + len(new)].hex(), b"".join(struct.pack("<I", w) for w in jp_words).hex()))
    for at, kind in UPSTREAM_PORTS.items():
        b = to_jp(at)
        game.append((f"{g.method(at)[0]['Name'].split('$$')[0].rsplit('.', 1)[-1]} port", b, j.data[b:b + 4].hex(), kind))
    # Not get_ServerPort, a four-byte branch to get_OriginalServerPort: eight bytes there would
    # overwrite the next getter. The original getter itself returns the port (as on Android).
    port = j.named("Dark.Networking.NetworkConfig$$get_OriginalServerPort")
    game.append(("NetworkConfig.get_OriginalServerPort", port, j.data[port:port + 8].hex(), "port:w0ret"))
    # The Japanese game's NetworkConfig asset names its server (api.app.nierreincarnation.jp), which
    # wins over the metadata default: its "is the serialized address empty" branch falls through.
    host = j.named("Dark.Networking.NetworkConfig$$get_OriginalServerAddress")
    _, length = j.method(host)
    calls = [at for at in range(host, host + length, 4) if word(j.data, at) & 0xFC000000 == 0x94000000]
    cbz = next(at for at in range(host, host + length, 4)
               if word(j.data, at) & 0xFF00001F == 0x34000000 and calls and at > calls[1])
    game.append(("NetworkConfig.get_OriginalServerAddress (serialized host)", cbz, j.data[cbz:cbz + 4].hex(),
                 struct.pack("<I", NOP).hex()))

    symbols = {name: upstream._parse_macho_symbols(data).get("_il2cpp_init") for name, data in (("global", g.data), ("jp", j.data))}
    unity = {"global": managers(g.data), "jp": managers(j.data)}
    if unity["global"][0][0] != 0xD2D060 or len(unity["global"]) != len(unity["jp"]):
        raise SystemExit("Unity's manager table: not where LunarDisplay.m reads it in the Global game")
    unity = {region: hits[0] for region, hits in unity.items()}

    lines = [
        '"""The Japanese iOS game\'s addresses for Bunker\'s changes (see ios_regions.py).',
        "",
        "Generated by ios/tools/derive_ios_regions.py from both 3.7.1 games' IL2CPP metadata;",
        'do not edit by hand."""',
        "",
        "# Global offset -> Japanese offset, for every site in ios/python's site tables.",
        "JP_OFFSETS = {",
        *(f"    0x{a:X}: 0x{b:X}," for a, b in sorted(offsets.items())),
        "}",
        "# Where the Japanese game's word, or Bunker's change to it, differs from Global's.",
        "JP_ORIGINAL = {",
        *(f"    0x{a:X}: 0x{w:08X}," for a, w in sorted(originals.items())),
        "}",
        "JP_PATCHED = {",
        *(f"    0x{a:X}: 0x{w:08X}," for a, w in sorted(patched.items())),
        "}",
        "# lunar-scripts' changes for the Japanese game: (what, offset, original, replacement);",
        "# a replacement \"port:wN\" loads the gRPC port into wN (\"port:w0ret\" also returns it).",
        "JP_GAME = (",
        *(f"    ({name!r}, 0x{b:X}, {old!r}, {new!r})," for name, b, old, new in game),
        ")",
        "# il2cpp_init's offset: the launcher tells the games apart by it (LunarDisplay.m).",
        f"IL2CPP_INIT = {{\"global\": 0x{symbols['global']:X}, \"jp\": 0x{symbols['jp']:X}}}",
        "# Unity's GetManagerFromContext load and its manager table (LunarDisplay.m, UnityStarted).",
        "UNITY_MANAGERS = {" + ", ".join(f'"{k}": (0x{a:X}, 0x{t:X})' for k, (a, t) in unity.items()) + "}",
        "",
    ]
    args.output.write_text("\n".join(lines), newline="\n")
    print(f"Mapped {len(offsets)} sites ({len(originals)} with other words, {len(patched)} other changes), "
          f"{len(game)} game patches, {len(to_jp.checked)} methods compared")
    for note in to_jp.notes:
        print("  differs:", note)


if __name__ == "__main__":
    main()
