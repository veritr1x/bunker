#!/usr/bin/env python3
"""Copy native/ to a folder without its group folders.

re[in]comp compiles and patches these files side by side. The copy differs from native/ only in
where a file is and in the includes that name a file's folder.
"""

from pathlib import Path, PurePosixPath
import posixpath
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
GROUPS = ("battle", "camera", "input", "mods", "real_time", "render", "ui")


def flat(path: PurePosixPath) -> PurePosixPath:
    return PurePosixPath(*path.parts[1:]) if path.parts[0] in GROUPS else path


def flat_native(sources: dict[PurePosixPath, bytes]) -> dict[PurePosixPath, bytes]:
    if len({flat(path) for path in sources}) != len(sources):
        raise RuntimeError("Two files in native/ have the same name")
    result = {}
    for path, source in sources.items():

        def include(match: re.Match[bytes], path: PurePosixPath = path) -> bytes:
            wanted = PurePosixPath(posixpath.normpath((path.parent / match[1].decode()).as_posix()))
            if wanted not in sources:
                return match[0]
            return b'#include "%s"' % posixpath.relpath(flat(wanted), flat(path).parent).encode()

        result[flat(path)] = re.sub(rb'#include "([^"\n]+)"', include, source)
    return result


def write(native: Path, target: Path) -> None:
    files = flat_native(
        {PurePosixPath(path.relative_to(native).as_posix()): path.read_bytes() for path in native.rglob("*") if path.is_file()}
    )
    # Leave an unchanged file alone, so a build that watches the copy does not start over.
    for path in [path for path in target.rglob("*") if path.is_file()]:
        if PurePosixPath(path.relative_to(target).as_posix()) not in files:
            path.unlink()
    for name, data in files.items():
        path = target / name
        if not path.is_file() or path.read_bytes() != data:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: flat_native.py FOLDER")
    write(ROOT / "native", Path(sys.argv[1]))
