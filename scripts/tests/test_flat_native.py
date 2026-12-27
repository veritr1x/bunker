"""The side-by-side copy of native/ that re[in]comp compiles."""

from pathlib import PurePosixPath

import pytest
from flat_native import flat_native, write


def paths(files):
    return {PurePosixPath(name): text.encode() for name, text in files.items()}


def test_group_folders_leave_paths_and_includes():
    grouped = {
        "ui/button.c": '#include "button.h"\n#include "../input/pad.h"\n#include "../start.h"\n#include <stdio.h>\n',
        "ui/button.h": "",
        "input/pad.h": '#include "missing.h"\n',
        "start.h": '#include "ui/button.h"\n',
        "host/session.h": '#include "../input/pad.h"\n',
    }

    assert flat_native(paths(grouped)) == paths(
        {
            "button.c": '#include "button.h"\n#include "pad.h"\n#include "start.h"\n#include <stdio.h>\n',
            "button.h": "",
            "pad.h": '#include "missing.h"\n',
            "start.h": '#include "button.h"\n',
            "host/session.h": '#include "../pad.h"\n',
        }
    )


def test_two_files_with_one_name_are_refused():
    with pytest.raises(RuntimeError, match="same name"):
        flat_native(paths({"ui/same.h": "", "input/same.h": ""}))


def test_write_refreshes_only_what_changed(tmp_path):
    native, target = tmp_path / "native", tmp_path / "flat"
    (native / "ui").mkdir(parents=True)
    (native / "ui/kept.h").write_text("kept\n")
    (native / "ui/changed.h").write_text("before\n")
    (native / "ui/removed.h").write_text("gone\n")
    write(native, target)
    kept = (target / "kept.h").stat().st_mtime_ns

    (native / "ui/changed.h").write_text("after\n")
    (native / "ui/removed.h").unlink()
    write(native, target)

    assert sorted(path.name for path in target.iterdir()) == ["changed.h", "kept.h"]
    assert (target / "changed.h").read_text() == "after\n"
    assert (target / "kept.h").stat().st_mtime_ns == kept
