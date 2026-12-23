"""Images, sounds, models and motions for the Archive: converted from asset bundles once, then kept as files."""
from __future__ import annotations

import os
import re
import shutil
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

from .locations import LOCATIONS, SKIES
from .objects import OBJECTS, actor_folder
from .performances import playable

# Bound concurrent filesystem probes across Archive requests.
MEDIA_WORKERS = 16
MEDIA_FILES = ThreadPoolExecutor(max_workers=MEDIA_WORKERS, thread_name_prefix="archive-media")

SIZES = {"thumb": 360, "view": 1400, "full": 0}
# Models the viewer shows: costumes, weapons, companions, Mama and the cast, story characters, enemies.
MODEL = r"(ch|wp|cm|ma|np|pc|pe|sp|um|mt)\d{6}"
# Bump when conversion changes: older files are deleted and browsers fetch the new ones.
VERSION = 4
# Only expire converted 3D files. Audio and artwork are unchanged.
MODEL_VERSION = 9
MOTION_VERSION = 6
BORROWED_RIGS = {
    "ch019001": "ch004001", "ch050001": "ch027001", "ma003001": "ma001001",
    "pc004002": "pc004001", "pc005001": "ch005001", "pc021001": "ma001001",
}


class Converted:
    """Files made from bundles under assetbundle/ by a host-supplied convert function (the native library on a phone)."""

    suffix = ""

    def __init__(self, assetbundle: Path, cache: Path, convert, *, version=VERSION):
        self.assetbundle, self.cache, self.convert = Path(assetbundle), Path(cache) / f"v{version}", convert
        if Path(cache).is_dir():
            for old in Path(cache).glob("v*"):
                if old != self.cache:
                    shutil.rmtree(old, ignore_errors=True)
        self.locks: dict[str, threading.Lock] = {}
        self.guard = threading.Lock()

    def file(self, path: str, *variant) -> Path:
        """The converted file for a bundle path, made on first use; a variant names a subfolder."""
        bundle = (self.assetbundle / path).resolve()
        if not self.convert or self.assetbundle.resolve() not in bundle.parents or bundle.suffix != ".assetbundle" or not bundle.is_file():
            raise FileNotFoundError(path)
        target = self.cache.joinpath(*variant) / Path(path).with_suffix(self.suffix)
        if target.is_file():
            return target
        with self.guard:
            lock = self.locks.setdefault(str(target), threading.Lock())
        with lock:  # one conversion per file, however many pages ask at once
            if not target.is_file():
                target.parent.mkdir(parents=True, exist_ok=True)
                error = str(self.convert(str(bundle), str(target), *self.arguments(*variant)) or "")
                if error:
                    raise ValueError(error)
        return target

    def arguments(self, *variant):
        return ()

    def size(self) -> int:
        return sum(f.stat().st_size for f in self.cache.rglob("*" + self.suffix)) if self.cache.is_dir() else 0


class Textures(Converted):
    """convert(bundle, target, max_side) -> "" or an error, writing a PNG."""

    suffix = ".png"

    def png(self, path: str, size: str) -> Path:
        if size not in SIZES:
            raise FileNotFoundError(path)
        return self.file(path, size)

    def arguments(self, size):
        return (SIZES[size],)


class Sounds(Converted):
    """convert(bundle, target) -> "" or an error, writing Ogg Vorbis."""

    suffix = ".ogg"

    def ogg(self, path: str) -> Path:
        return self.file(path)


class Waves(Converted):
    """Small, separate playback cache for WebViews without an Ogg Vorbis decoder."""

    suffix = ".wav"

    def wav(self, path: str) -> Path:
        # A long track is much larger as PCM. Serialise the fallback decoder,
        # and give recent files time to serve the player's range requests.
        with self.playback:
            target = self.file(path)
            try:
                target.touch(exist_ok=True)
                if not self.last_trim or time.monotonic() - self.last_trim > 30:
                    self.last_trim = time.monotonic()
                    files = sorted(((f.stat().st_mtime, f) for f in self.cache.rglob("*.wav")), reverse=True)
                    used = 0
                    for stamp, f in files:
                        used += f.stat().st_size
                        if used > 96 * 1024 * 1024 and f != target and time.time() - stamp > 120:
                            f.unlink(missing_ok=True)
            except OSError:
                pass  # A player can still have the file open.
            return target

    def __init__(self, assetbundle, cache, convert):
        super().__init__(assetbundle, cache, convert)
        self.playback = threading.Lock()
        self.last_trim = 0.0


def catalog_root(path):
    """Resolve resource junctions once per listing so bulk probes use the current target."""
    return os.path.realpath(path) if os.name == "nt" else os.fspath(path)


@lru_cache(maxsize=2048)
def _model_paths(actors, asset):
    folder = os.path.join(actors, asset, "mesh")
    return os.path.join(folder, f"sk_{asset}.assetbundle"), os.path.join(folder, f"{asset}.assetbundle")


class Models:
    """convert(actor_folder, target_glb) -> "" or an error: a costume or weapon as glTF, made on first use."""

    def __init__(self, assetbundle: Path, cache: Path, convert):
        self.actors = Path(assetbundle) / "3d" / "actor"
        self.environments = self.actors.parent / "background" / "unique"
        self.scenery_lock = threading.Lock()
        self.files = Converted(assetbundle, cache, convert, version=MODEL_VERSION)

    def glb(self, asset: str) -> Path:
        if not self.files.convert or not self.has(asset):
            raise FileNotFoundError(asset)
        return self._convert(actor_folder(self.actors, asset), self.files.cache / f"{asset}.glb")

    # Only these self-contained sets have validated meshes, floor placement and lighting.
    STAGES = (
        "bg007001", "fd002003", "bg002001", "fd007004",
        "bg007004", "fd004002", "fd005003", "fd900002",
        "bg007002", "fd007007", "bg005001", "bg007003",
        "fd026001", "bg007005", *LOCATIONS,
    )

    def stages(self):
        if not self.files.convert:
            return []
        return [key for key in self.STAGES if (self.environments / key / f"{key}.assetbundle").is_file()]

    def environment(self, asset: str, full: bool = False) -> Path:
        """A 3D set; full keeps its textures at their own size (the converter knows by the folder, mobile.Model)."""
        if not self.files.convert or asset not in self.STAGES:
            raise FileNotFoundError(asset)
        folder = self.environments / asset
        if not (folder / f"{asset}.assetbundle").is_file():
            raise FileNotFoundError(asset)
        target = (self.files.cache / "stages").joinpath(*["full"] * full) / f"{asset}.glb"
        # A phone should only have to decode one full set of textures at a time.
        with self.scenery_lock:
            return self._convert(folder, target)

    def sky(self, asset: str) -> Path:
        """Only the sky of a 3D set, to put behind another."""
        if not self.files.convert or not any(asset in line for line in SKIES):
            raise FileNotFoundError(asset)
        folder = self.environments / asset
        if not (folder / f"{asset}.assetbundle").is_file():
            raise FileNotFoundError(asset)
        with self.scenery_lock:
            return self._convert(folder, self.files.cache / "stages" / "sky" / f"{asset}.glb")

    def _convert(self, folder: Path, target: Path) -> Path:
        if target.is_file():
            return target
        with self.files.guard:
            lock = self.files.locks.setdefault(str(target), threading.Lock())
        with lock:
            if not target.is_file():
                target.parent.mkdir(parents=True, exist_ok=True)
                error = str(self.files.convert(str(folder), str(target)) or "")
                if error:
                    raise ValueError(error)
        return target

    def has(self, asset: str) -> bool:
        """A costume (ch008001), companion (cm001001), other figure or enemy with a skeleton; a weapon (wp001002)
        with one or its own prefab; an enemy whose look borrows its family's skeleton (mt002004 uses mt002001's)."""
        if asset in OBJECTS:
            folder = actor_folder(self.actors, asset)
            return any(os.path.isfile(path) for path in _model_paths(folder.parent, folder.name))
        if not re.fullmatch(MODEL, asset):
            return False
        own, mesh = self._model_files(asset)
        return own or (mesh and (asset.startswith("wp") or self._family_skeleton(asset[:5])))

    def _family_skeleton(self, family: str, *, actors=None) -> bool:
        actors = self.actors if actors is None else actors
        primary = family + "001"
        return (actors / primary / "mesh" / f"sk_{primary}.assetbundle").exists() or any(
            actors.glob(f"{family}*/mesh/sk_{family}*.assetbundle"))

    def _model_files(self, asset: str, shared_skeletons=(), *, actors=None) -> tuple[bool, bool]:
        skeleton, mesh = _model_paths(self.actors if actors is None else actors, asset)
        if asset[:5] in shared_skeletons:
            if os.path.isfile(mesh):
                return False, True
            return os.path.isfile(skeleton), False
        own = os.path.isfile(skeleton)
        if not own and asset in BORROWED_RIGS:
            source = self.actors if actors is None else actors
            return os.path.isfile(mesh) and os.path.isfile(_model_paths(source, BORROWED_RIGS[asset])[0]), False
        return own, not own and asset.startswith(("wp", "mt")) and os.path.isfile(mesh)

    def available(self, assets) -> set[str]:
        assets = list(assets)
        objects = {asset for asset in assets if asset in OBJECTS and self.has(asset)}
        assets = [asset for asset in assets if re.fullmatch(MODEL, asset)]
        actors = Path(catalog_root(self.actors))
        counts = Counter(asset[:5] for asset in assets if asset.startswith("mt"))
        # Most looks in large enemy families have a mesh and use the primary
        # skeleton. Check that skeleton once before probing their mesh files.
        shared = {family for family, count in counts.items() if count >= MEDIA_WORKERS
                  and os.path.exists(_model_paths(actors, family + "001")[0])}

        def check_group(group):
            return [(asset, self._model_files(asset, shared, actors=actors)) for asset in group]

        # Probe in batches so checking each variant does not schedule a separate task.
        groups = [assets[i::MEDIA_WORKERS] for i in range(min(MEDIA_WORKERS, len(assets)))]
        present, skeletons, borrowed = objects, set(shared), {}
        for group in MEDIA_FILES.map(check_group, groups):
            for asset, (own, mesh) in group:
                if own:
                    present.add(asset)
                    skeletons.add(asset[:5])
                elif mesh and asset.startswith("wp"):
                    present.add(asset)
                elif mesh and asset.startswith("mt"):
                    borrowed.setdefault(asset[:5], []).append(asset)
        for family, variants in borrowed.items():
            if family in skeletons or self._family_skeleton(family, actors=actors):
                present.update(variants)
        return present


class Motions:
    """convert(clip_bundle, actor_folder, target_json) -> "" or an error: a motion as three.js clip JSON for one costume."""

    def __init__(self, assetbundle: Path, cache: Path, convert):
        self.root = Path(assetbundle)
        self.files = Converted(assetbundle, cache, convert, version=MOTION_VERSION)

    def ready(self, asset: str) -> bool:
        """The prefab itself carries the binding paths on shared rigs."""
        if not self.files.convert or (asset not in OBJECTS and not re.fullmatch(MODEL, asset)) or asset.startswith("wp"):
            return False
        folder = actor_folder(self.root / "3d" / "actor", asset)
        skeleton, prefab = _model_paths(folder.parent, folder.name)
        borrowed = asset.startswith("mt") or asset in BORROWED_RIGS or asset in OBJECTS
        return os.path.isfile(skeleton) or (borrowed and os.path.isfile(prefab))

    def json(self, asset: str, clip: str) -> Path:
        if not self.ready(asset) or not playable(asset, clip):
            raise FileNotFoundError(clip)
        # playable restricts the source to the rig or an explicit controller
        # reference. Always bind to the requested actor's own skeleton.
        family = clip.split("_", 3)[2]
        bundle = self.root / "3d" / "motion" / family / "general" / f"{clip}.assetbundle"
        actor = actor_folder(self.root / "3d" / "actor", asset)
        if not bundle.is_file():
            raise FileNotFoundError(clip)
        target = self.files.cache / asset / f"{clip}.json"
        if target.is_file():
            return target
        with self.files.guard:
            lock = self.files.locks.setdefault(str(target), threading.Lock())
        with lock:
            if not target.is_file():
                target.parent.mkdir(parents=True, exist_ok=True)
                error = str(self.files.convert(str(bundle), str(actor), str(target)) or "")
                if error:
                    raise ValueError(error)
        return target
