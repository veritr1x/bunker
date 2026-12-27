"""Replacement game bundles for the phone players.

A pack supplies plain UnityFS bundles keyed by the game's asset path. The phone
installs each enabled pack's set as one texture-pack-shaped slot that Bunker's
server already serves (overlays/server/internal/translation/textures.go): the
file masked as the game stores it, and list.bin's size, md5 and CRC.
"""

import hashlib
import json
import re
import struct
import tempfile
import zlib
from pathlib import Path

# Unity build targets of the game's clients, as in Bunker's mobile/bundleplatform.
TARGETS = {"android": 13, "ios": 9}
PATH = re.compile(r"[A-Za-z0-9_.-]+(?:\)[A-Za-z0-9_.-]+)*\Z")
# Bounds on sizes a stranger's header states, before anything is allocated.
MAX_INFO = 16 * 1024 * 1024
MAX_BLOCK = 128 * 1024 * 1024
MAX_STREAM = 1024 * 1024 * 1024
HEAD = 512


def asset_path(value):
    """The game's own list path, for example ui)costume)ch008001)ch008001_full."""
    if not isinstance(value, str) or len(value) > 255 or not PATH.match(value):
        raise ValueError(f"Invalid game asset path {value!r}")
    return value


def _decompress(kind, data, size, name):
    if kind == 0:
        out = data
    elif kind in (2, 3):
        try:
            import lz4.block  # noqa: PLC0415 - the mod tools run without it until a pack has an LZ4 bundle
        except ImportError:
            raise ValueError("Checking LZ4 bundles needs the lz4 module") from None
        try:
            out = lz4.block.decompress(data, uncompressed_size=size)
        except Exception:
            raise ValueError(f"{name} has a damaged LZ4 block") from None
    else:
        raise ValueError(f"{name} uses compression {kind}. Save it uncompressed or with LZ4.")
    if len(out) != size:
        raise ValueError(f"{name} has a block of the wrong size")
    return out


def _platform(head):
    """A serialized file's build target, as bundleplatform.serializedPlatform reads it."""
    if len(head) < 20:
        return None
    version = struct.unpack_from(">I", head, 8)[0]
    if not 9 <= version <= 50:
        return None  # a resource (.resS) file
    start = 48 if version >= 22 else 20
    end = head.find(b"\0", start)
    if end < 0 or end + 5 > len(head):
        return None
    return struct.unpack_from("<I" if head[16] == 0 else ">I", head, end + 1)[0]


def read(stream, platform, name):
    """Check an unmasked UnityFS bundle built for this phone and return list.bin's CRC: the CRC-32 of the whole uncompressed block stream, every block in order."""

    def take(n):
        data = stream.read(n)
        if len(data) != n:
            raise ValueError(f"{name} is truncated")
        return data

    def text():
        out = bytearray()
        while len(out) < 64:
            c = take(1)
            if c == b"\0":
                return bytes(out)
            out += c
        raise ValueError(f"{name} has a damaged header")

    if text() != b"UnityFS":
        raise ValueError(f"{name} is not an unmasked UnityFS bundle")
    version = struct.unpack(">I", take(4))[0]
    text(), text()
    _, packed, size, flags = struct.unpack(">QIII", take(20))
    if version >= 7:
        take(-stream.tell() % 16)
    if size > MAX_INFO:
        raise ValueError(f"{name} has a damaged header")
    if flags & 0x80:
        here = stream.tell()
        stream.seek(-packed, 2)
        info = take(packed)
        stream.seek(here)
    else:
        info = take(packed)
    if flags & 0x200:
        take(-stream.tell() % 16)
    info = _decompress(flags & 0x3F, info, size, name)
    try:
        (count,) = struct.unpack_from(">I", info, 16)
        blocks = [struct.unpack_from(">IIH", info, 20 + 10 * i) for i in range(count)]
        at = 20 + 10 * count
        (nodes,) = struct.unpack_from(">I", info, at)
        at += 4
        starts = []
        for _ in range(nodes):
            offset, length, _ = struct.unpack_from(">QQI", info, at)
            end = info.index(b"\0", at + 20)
            starts.append((offset, length))
            at = end + 1
    except (struct.error, ValueError):
        raise ValueError(f"{name} has a damaged block list") from None
    total = sum(u for u, _, _ in blocks)
    if total > MAX_STREAM or any(u > MAX_BLOCK for u, _, _ in blocks) or any(o + n > total for o, n in starts):
        raise ValueError(f"{name} has a damaged block list")
    heads = [bytearray() for _ in starts]
    crc = position = 0
    for raw, packed, kind in blocks:
        chunk = _decompress(kind & 0x3F, take(packed), raw, name)
        crc = zlib.crc32(chunk, crc)
        for (offset, _), slot in zip(starts, range(len(heads)), strict=False):
            lo, hi = max(offset, position), min(offset + HEAD, position + raw)
            if lo < hi:
                heads[slot].extend(chunk[lo - position : hi - position])
        position += raw
    found = {_platform(bytes(h)) for h in heads} - {None}
    if not found:
        raise ValueError(f"{name} has no serialized file")
    if found != {TARGETS[platform]}:
        raise ValueError(f"{name} is not built for {platform}")
    return crc


def mask(name):
    """Octo's mask for a bundle path (MaskBytes in Bunker's mobile/unityasset)."""
    chars = name.encode("ascii")
    n = len(chars)
    buf = bytearray(2 * n)
    for i, c in enumerate(chars):
        buf[2 * i] = c
        buf[2 * n - 1 - 2 * i] = c ^ 0xFF
    h = 0xBB
    for b in buf:
        h = ((h & 1) << 7 | h >> 1) ^ b
    return bytes(b ^ h for b in buf)


def masked_copy(source, target, path):
    """Write source masked as the game's files are (version 0x31: the first 256 bytes) and return its size and md5."""
    key, digest, size = mask(path), hashlib.md5(usedforsecurity=False), 0
    with source.open("rb") as src, target.open("xb") as dest:
        block = bytearray(src.read(256))
        for i in range(1, len(block)):
            block[i] ^= key[i % len(key)]
        block[0] = 0x31
        while block:
            dest.write(block)
            digest.update(block)
            size += len(block)
            block = src.read(1024 * 1024)
    return size, digest.hexdigest()


def install(root, platform, list_md5, objects, mod, cache):
    """Install one enabled pack's replacements as a slot and return its id.

    The id keeps the shape `scene-<32 hex>` that the server's fallback to
    external-mod-scenes accepts, so no server change is needed.
    """
    paths = sorted(mod["bundles"].items())
    seed = json.dumps([list_md5, platform, paths]).encode()
    slot = "scene-" + hashlib.sha256(b"bundles\0" + seed).hexdigest()[:32]
    target = root / (slot + "." + platform)
    if target.exists():
        # Written whole and renamed into place, so only a damaged copy differs.
        try:
            rows = json.loads((target / "pack.json").read_bytes())["bundles"]
            if sorted(r["path"] for r in rows.values()) == [p for p, _ in paths] and all(
                (target / "bundles" / (k + ".assetbundle")).stat().st_size == r["size"] for k, r in rows.items()
            ):
                return slot
        except (OSError, ValueError, KeyError, TypeError):
            pass
        raise ValueError("A cached bundle replacement is incomplete.")
    rows = {}
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        folder = Path(tmp) / "pack"
        (folder / "bundles").mkdir(parents=True)
        for path, asset in paths:
            key = objects[path]
            source = cache / asset
            with source.open("rb") as stream:
                crc = read(stream, platform, asset)
            size, md5 = masked_copy(source, folder / "bundles" / (key + ".assetbundle"), path)
            rows[key] = {"path": path, "size": size, "crc": crc, "md5": md5}
        pack = {
            "format": 1,
            "id": slot,
            "platform": platform,
            "name": "Bundle replacements",
            "version": "1",
            "list_md5": list_md5,
            "scale": 1,
            "bundles": rows,
        }
        (folder / "pack.json").write_text(json.dumps(pack), encoding="utf-8")
        folder.rename(target)
    return slot
