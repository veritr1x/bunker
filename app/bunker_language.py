"""Language packs on the device, for Pod Programs › Language.

The server applies <assetRoot>/translation/active.json (a copy of the chosen pack) the next time it
starts and reports what it did in status.json beside it (overlays/server/internal/translation).
Packs come shipped with Bunker (shipped_languages/, scripts/language_packs.py) or loaded by the player
into translation/packs/. A loaded pack comes from strangers: it is read with the server's own rules
(pack.go), and only its language code, once it looks like one, becomes a file name.
"""

from __future__ import annotations

import contextlib
import json
import re
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TypeGuard

import pod_file_cache
from bunker_text import t

MAX_PACK_BYTES = 64 << 20  # pack.go MaxPackBytes
ENGLISH_TEXTS = 143565  # the game's English texts (3.7.1, the only version Bunker accepts)
CODE = re.compile(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8}){0,3}")  # whole string (fullmatch): "pt\n" is not a code
FIELDS = ("format", "language", "name", "version", "game", "master", "bunker")


def _reject_constant(name):
    raise ValueError(name)  # NaN, Infinity: not a number the server reads


class PackError(ValueError):
    """Why a pack or a choice was refused, in words for the player."""


@dataclass
class PackInfo:
    source: str  # "shipped" or "loaded"
    language: str
    name: str
    version: str
    texts: int  # translated texts the server will use
    path: Path

    @property
    def percent(self) -> int:
        return min(100, round(100 * self.texts / ENGLISH_TEXTS))


def read_pack(data: bytes, source: str = "loaded", path: Path = Path()) -> PackInfo:
    """A pack's description, or PackError when the server would not use it."""
    if len(data) > MAX_PACK_BYTES:
        raise PackError(t("pods.language.pack_too_large"))
    try:
        pack = json.loads(data.decode("utf-8"), parse_constant=_reject_constant)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise PackError(t("pods.language.pack_not_json")) from None
    if not isinstance(pack, dict) or type(pack.get("format")) is not int or pack["format"] != 1:
        raise PackError(t("pods.language.pack_no_format"))
    # The server matches these names ignoring case and keeps the last: a second spelling would change what it reads.
    if any(key.lower() in FIELDS and key != key.lower() for key in pack):
        raise PackError(t("pods.language.pack_capitals"))
    language = pack.get("language")
    if not isinstance(language, str) or not CODE.fullmatch(language):
        raise PackError(t("pods.language.pack_bad_code"))
    if any(field in pack and not isinstance(pack[field], str) for field in ("name", "version")):
        raise PackError(t("pods.language.pack_name_not_text"))
    game = pack.get("game", {})
    if not isinstance(game, dict):
        raise PackError(t("pods.language.pack_game_not_keys"))
    if not isinstance(pack.get("bunker", {}), dict):
        raise PackError(t("pods.language.pack_bunker_not_keys"))
    texts = sum(1 for value in game.values() if isinstance(value, str) and value and "\n" not in value and "\r" not in value)
    return PackInfo(source, language, pack.get("name") or language, pack.get("version", ""), texts, path)


def _write(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_name("." + path.name + ".tmp")
    pending.write_bytes(data)
    pending.replace(path)


def _read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except OSError:
        return None


def _description(stream):
    try:
        return read_pack(stream.read(MAX_PACK_BYTES + 1))
    except PackError:
        return None


def _kept_description(was) -> TypeGuard[list]:
    """Whether was is an entry packs() wrote: [file identity, [language, name, version, texts]]."""
    if not (isinstance(was, list) and len(was) == 2 and isinstance(was[1], list) and len(was[1]) == 4):
        return False
    language, name, version, texts = was[1]
    return all(isinstance(v, str) for v in (language, name, version)) and type(texts) is int


SHIPPED_DIR = Path(__file__).resolve().parent / "shipped_languages"


def for_config(config, shipped_dir: Path | None = None) -> Languages:
    """The device's packs at Pod Programs' paths.

    The server's translation folder beside its assets, and the choice of a shipped pack in Pod Programs' own folder
    (where the launchers look for it).
    """
    return Languages(config.ASSETS_DIR.parent / "translation", shipped_dir or SHIPPED_DIR, config.DATA_DIR / "language.json")


class Languages:
    """The packs on the device and the choice between them."""

    def __init__(self, translation_dir: Path, shipped_dir: Path, choice_path: Path | None = None):
        self.translation_dir = Path(translation_dir)
        self.shipped_dir = Path(shipped_dir)
        # A shipped pack chosen: kept so that a Bunker update's revised pack replaces the active copy (refresh).
        self.choice_path = Path(choice_path) if choice_path else None
        # Beside the choice: what each pack file held when it was last read (packs).
        self.described_path = self.choice_path.with_name("language-packs.json") if self.choice_path else None
        self.loaded_dir = self.translation_dir / "packs"
        self.active_path = self.translation_dir / "active.json"
        self.status_path = self.translation_dir / "status.json"

    def _folder(self, source: str) -> Path:
        return self.shipped_dir if source == "shipped" else self.loaded_dir

    def packs(self) -> list[PackInfo]:
        """Shipped packs, then loaded ones, each by language; unreadable files are left out."""
        kept = self._described()
        seen = {}
        found = []
        for source in ("shipped", "loaded"):
            for path in sorted(self._folder(source).glob("*.json")):
                # Counting a pack's texts reads all of it, some 15 MB each: once per file, not once per run.
                key, stamp = f"{source}/{path.name}", pod_file_cache.version(path)
                was = kept.get(key)
                if stamp and _kept_description(was) and was[0] == list(stamp):
                    language, name, version, texts = was[1]
                    info = PackInfo(source, language, name, version, texts, path)
                else:
                    info = pod_file_cache.read(path, _description)
                if info and stamp:
                    seen[key] = [list(stamp), [info.language, info.name, info.version, info.texts]]
                if info and path.stem == info.language:
                    found.append(replace(info, source=source, path=path))
        if seen != kept and self.described_path:
            with contextlib.suppress(OSError):
                _write(self.described_path, json.dumps(seen).encode())
        return found

    def _described(self) -> dict:
        """What packs() last read from each file, by "source/name": the file's identity, then its description."""
        try:
            kept = json.loads(self.described_path.read_bytes()) if self.described_path else {}
        except (OSError, ValueError):
            return {}
        return kept if isinstance(kept, dict) else {}

    def load(self, data: bytes) -> PackInfo:
        """Keep a pack the player chose, replacing a loaded pack of the same language."""
        info = read_pack(data)
        path = self.loaded_dir / f"{info.language}.json"
        _write(path, data)
        info.path = path
        return info

    def _pack_path(self, source: str, language: str) -> Path:
        if source not in ("shipped", "loaded") or not CODE.fullmatch(language or ""):
            raise PackError(t("pods.language.unknown_language"))
        path = self._folder(source) / f"{language}.json"
        if not path.is_file():
            if source == "shipped":
                raise PackError(t("pods.language.no_shipped_pack", language=language))
            raise PackError(t("pods.language.no_loaded_pack", language=language))
        return path

    def remove(self, language: str):
        """Delete a loaded pack; when it is the active one, go back to English."""
        path = self._pack_path("loaded", language)
        if self.active() == f"loaded:{language}":
            self.active_path.unlink(missing_ok=True)
        path.unlink()

    def choose(self, choice: str):
        """Set the active pack to "en", "shipped:<code>" or "loaded:<code>"."""
        if choice == "en":
            self.active_path.unlink(missing_ok=True)
            self._record(None)
            return
        source, _, language = (choice or "").partition(":")
        path = self._pack_path(source, language)
        _write(self.active_path, path.read_bytes())
        self._record(choice if source == "shipped" else None)

    def _record(self, choice: str | None):
        if not self.choice_path:
            return
        if choice:
            _write(self.choice_path, json.dumps({"choice": choice}).encode())
        else:
            self.choice_path.unlink(missing_ok=True)

    def refresh(self) -> bool:
        """After a Bunker update: a chosen shipped pack the update revised replaces the active copy.

        True when the active pack changed. A language no longer shipped keeps its last copy.
        """
        try:
            choice = json.loads(self.choice_path.read_text(encoding="utf-8"))["choice"] if self.choice_path else ""
        except (OSError, ValueError, KeyError, TypeError):
            return False
        source, _, language = str(choice).partition(":")
        if source != "shipped" or not CODE.fullmatch(language):
            return False
        path = self.shipped_dir / f"{language}.json"
        digest = pod_file_cache.read(path, pod_file_cache.sha256)
        if digest is None or digest == pod_file_cache.read(self.active_path, pod_file_cache.sha256):
            return False
        shipped = _read(path)
        if shipped is None:
            return False
        try:
            read_pack(shipped)
        except PackError:
            return False
        _write(self.active_path, shipped)
        return True

    def active(self, packs: list[PackInfo] | None = None) -> str:
        """The choice the active pack matches, "en" without one, or "other" (packs: from packs(), to read them once)."""
        digest = pod_file_cache.read(self.active_path, pod_file_cache.sha256)
        if digest is None:
            return "en"
        for info in self.packs() if packs is None else packs:
            if pod_file_cache.read(info.path, pod_file_cache.sha256) == digest:
                return f"{info.source}:{info.language}"
        return "other"

    def status(self) -> dict:
        """What the server last reported (status.json), or off."""
        try:
            status = json.loads(self.status_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"state": "off"}
        return status if isinstance(status, dict) and isinstance(status.get("state"), str) else {"state": "off"}
