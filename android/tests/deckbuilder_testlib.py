"""Shared setup for android/tests/test_deckbuilder_*.py.

The game's master data is not in the repository. Real-data tests read the JSON
dump from DECKBUILDER_MASTER, or .build/deckbuilder/master (filled by
scripts/deck_tools/build_deckbuilder_fixtures.py --master), and are skipped without it.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
from contextlib import contextmanager
from functools import cache
from pathlib import Path

import pytest
from deckbuilder import model, sim, stage
from deckbuilder.tables import Tables

ROOT = Path(__file__).resolve().parents[2]

FIX = ROOT / "android/tests/fixtures/deckbuilder"
BUILD = ROOT / ".build/deckbuilder"
MASTER = Path(os.environ.get("DECKBUILDER_MASTER") or BUILD / "master")
MASTER_BIN = Path(os.environ.get("DECKBUILDER_MASTER_BIN") or BUILD / "master.bin.e")
NAMES = Path(os.environ.get("DECKBUILDER_NAMES") or BUILD / "names")
EDIT = BUILD / ("bunker-edit.exe" if os.name == "nt" else "bunker-edit")
HAVE_MASTER = (MASTER / "EntityMCostumeTable.json").exists()
needs_master = pytest.mark.skipif(
    not HAVE_MASTER, reason=f"no master data in {MASTER} (run scripts/deck_tools/build_deckbuilder_fixtures.py --master)"
)


@cache
def tables():
    return Tables(MASTER, NAMES if NAMES.exists() else None)


def _edit_tool():
    """bunker-edit, built from the prepared server tree when missing."""
    go = shutil.which("go")
    if not EDIT.exists() and (ROOT / "server/cmd/bunker-edit").exists() and go:
        subprocess.run([go, "build", "-o", str(EDIT), "./cmd/bunker-edit"], cwd=ROOT / "server", check=True)  # noqa: S603 - fixed test command
    return EDIT if EDIT.exists() else None


HAVE_STAGE = (
    HAVE_MASTER and MASTER_BIN.exists() and (EDIT.exists() or ((ROOT / "server/cmd/bunker-edit").exists() and bool(shutil.which("go"))))
)
needs_stage = pytest.mark.skipif(
    not HAVE_STAGE,
    reason="no master.bin.e or server tree for bunker-edit (run scripts/prepare.py and build_deckbuilder_fixtures.py --master-bin)",
)


def cli_invoke(stage_path: Path):
    """An invoke(payload) -> dict for deckbuilder.stage that runs bunker-edit on stage_path.

    It runs the way the Android bridge's deckbuilder_stage target does.
    """
    tool = _edit_tool()
    if tool is None:
        pytest.skip("bunker-edit could not be built")

    def invoke(payload):
        if payload.get("action") == "stage_new":
            out = subprocess.run(  # noqa: S603 - fixed test command
                [str(tool), "new-stage", str(stage_path)], capture_output=True, text=True, check=False
            )
        else:
            body = dict(payload, db_path=str(stage_path), user_id=1, master_data_path=str(MASTER_BIN))
            body.pop("target", None)
            out = subprocess.run(  # noqa: S603 - fixed test command
                [str(tool)], input=json.dumps(body), capture_output=True, text=True, check=False
            )
        result = json.loads(out.stdout.strip().splitlines()[-1]) if out.stdout.strip() else {"ok": False, "error": out.stderr}
        if not result.get("ok"):
            raise RuntimeError(f"{payload.get('action')}: {result.get('error')}")
        return result

    return invoke


@contextmanager
def stage_dir():
    """Yield (temporary directory under BUILD, path for its stage.db), cleaning up afterwards."""
    d = tempfile.TemporaryDirectory(dir=BUILD)
    try:
        yield d, Path(d.name) / "stage.db"
    finally:
        d.cleanup()


def open_save(path: Path, user_id=1):
    """Read-only model.Save for a stage database."""
    return model.Save(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True), user_id)


@contextmanager
def staged_save(plan, t=None):
    """Build a stage from plan and yield (temporary directory, path, model.Save)."""
    t = tables() if t is None else t
    with stage_dir() as (d, path):
        stage.Stager(cli_invoke(path), t).build(**plan)
        save = open_save(path)
        try:
            yield d, path, save
        finally:
            save.db.close()


@contextmanager
def use_sim(t=None):
    """Bind deckbuilder.sim to the master data, restoring a previous binding afterwards."""
    t = tables() if t is None else t
    previous = getattr(sim, "_tables", None)
    sim.use(t)
    try:
        yield
    finally:
        if previous is not None and previous is not t:
            sim.use(previous)


def save_decks():
    """(fixture name, fixture dict, inputs for model.Deck.from_inputs) for every save deck."""
    out = []
    for f in sorted((FIX / "decks").glob("save_*.json")):
        d = json.loads(f.read_text())
        inputs = dict(d["inputs"])
        inputs["tables"] = json.loads((FIX / "saves" / f"{inputs.pop('save')}.json").read_text())
        out.append((f.name, d, inputs))
    return out
