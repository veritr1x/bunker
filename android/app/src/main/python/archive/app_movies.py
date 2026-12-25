"""The videos inside the game's own app (its Movie folder), which its downloads do not have."""

from __future__ import annotations

import shutil
import tempfile
import zipfile
from pathlib import Path

# Name -> width / height of the picture. The game draws these over a scene: the file's upper half is the
# picture and its lower half the mask, so only the upper half is shown.
SHAPES = {"picturebook_default.mp4": 1334 / 1001, "picturebook_student.mp4": 1334 / 1001, "winaura.mp4": 16 / 9}


class AppMovies:
    def __init__(self, folders=(), apk: Path | None = None, cache: Path | None = None):
        """Look in folders, where the app's Movie folder may be, or in apk, the app itself (Android).

        A video in the app is copied to cache before it is played, since a page asks for parts of it.
        """
        self.folders, self.apk, self.cache = [Path(f) for f in folders], apk, cache

    def files(self) -> dict[str, int]:
        """The videos there are, with their sizes."""
        for folder in self.folders:
            found = {name: (folder / name).stat().st_size for name in SHAPES if (folder / name).is_file()}
            if found:
                return found
        if self.apk is None:
            return {}
        try:
            with zipfile.ZipFile(self.apk) as app:
                sizes = {i.filename: i.file_size for i in app.infolist()}
        except (OSError, zipfile.BadZipFile):
            return {}
        return {name: sizes["assets/Movie/" + name] for name in SHAPES if "assets/Movie/" + name in sizes}

    def path(self, name: str) -> Path | None:
        if name not in SHAPES:
            return None
        for folder in self.folders:
            if (folder / name).is_file():
                return folder / name
        size = self.files().get(name)
        if size is None or self.apk is None or self.cache is None:
            return None
        target = self.cache / name
        if not target.is_file() or target.stat().st_size != size:
            self.cache.mkdir(parents=True, exist_ok=True)
            with (
                zipfile.ZipFile(self.apk) as app,
                app.open("assets/Movie/" + name) as source,
                tempfile.NamedTemporaryFile(dir=self.cache, delete=False) as copy,
            ):
                shutil.copyfileobj(source, copy)
            Path(copy.name).replace(target)
        return target


def find(asset_root: Path, archive_root: Path) -> AppMovies:
    """Find the app's own videos on this device.

    The computer player keeps the app's files beside the save; an iPhone has them in the app this runs in;
    on Android the launcher writes down where the APK is (FilesStore.noticeSource).
    """
    folders = [archive_root.parent / "apk-assets" / "Movie"]
    folders += [p / "Data/Raw/Movie" for p in Path(__file__).resolve().parents if p.suffix == ".app"]
    try:
        apk = (asset_root / "notices" / "source.txt").read_text("utf-8").splitlines()[0]
    except (OSError, ValueError, IndexError):
        apk = ""
    return AppMovies(folders, Path(apk) if apk.endswith(".apk") else None, archive_root / "movies")
