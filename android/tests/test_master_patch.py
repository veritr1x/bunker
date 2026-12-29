"""The builders and Pod Programs must apply the same regional Everything open preset."""

import json
import os
import shutil
from pathlib import Path

import android_calendar as cal
import android_content as content
import android_patcher as patcher
import assemble_apk
import pytest
from lunar_base.web import config

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    ("variable", "filename"),
    [("BUNKER_TEST_MASTER", "20240404193219.bin.e"), ("BUNKER_TEST_JP_MASTER", "20240405123139.bin.e")],
)
def test_builds_start_with_everything_open(variable, filename, tmp_path, monkeypatch):
    original = Path(os.environ.get(variable) or ROOT / "inputs" / filename)
    if not original.is_file():
        pytest.skip(f"needs {variable} or inputs/{filename}")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "GAME_DB_PATH", tmp_path / "game.db")
    monkeypatch.setattr(config, "NAMES_DIR", tmp_path / "names", raising=False)
    monkeypatch.setattr(config, "MASTERDATA_DIR", tmp_path / "masterdata")
    config.MASTERDATA_DIR.mkdir()
    shutil.copyfile(original, patcher.folder() / "origin.bin.e")

    # Give the in-game picker the same regional banners, chapters and exchanges as a fresh install.
    toc, blob = cal.read_master(original)
    schemas = cal.dump_masterdata.load_schemas()
    for name in (
        "m_mom_banner",
        "m_event_quest_chapter",
        "m_shop",
        "m_gacha_medal",
        "m_shop_item",
        "m_shop_item_cell",
        "m_shop_item_cell_group",
    ):
        rows = cal.table_rows(toc, blob, {}, schemas, name)
        (config.MASTERDATA_DIR / f"{schemas[name][0]}Table.json").write_text(json.dumps(rows), encoding="utf-8")
    built = tmp_path / "builder.bin.e"
    built.write_bytes(assemble_apk.patch_master(original.read_bytes()))
    monkeypatch.setattr(config, "find_master_data_bin", lambda: built)
    assert patcher.register_builder()
    cfg = patcher.get_config()
    assert patcher.current_choices(cfg) == (content.everything(), True)

    target = tmp_path / "everything.bin.e"
    monkeypatch.setattr(patcher, "activate", lambda path, *_: shutil.copyfile(path, target))
    choices = patcher.apply_choices(content.everything(), cfg)
    assert built.read_bytes() == target.read_bytes()
    assert json.loads((tmp_path / "content.json").read_bytes()) == content.server_choice(choices, cfg)
