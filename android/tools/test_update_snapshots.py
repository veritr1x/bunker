#!/usr/bin/env python3
"""Pod Programs lists the server's "Before update" snapshots and never prunes them."""

import tempfile
from pathlib import Path

import android_runtime
import pytest
from web.services import backup_service

from web import config

ROOT = Path(__file__).resolve().parents[2]


class TestUpdateSnapshot:
    @pytest.fixture(autouse=True)
    def snapshot_env(self):
        self.t = tempfile.TemporaryDirectory()
        try:
            work = Path(self.t.name)
            (work / "saves").mkdir()
            android_runtime.configure(work / "saves", work / "server", work / "tools", None)
            self.config, self.backups = config, backup_service
            yield
        finally:
            self.t.cleanup()

    def write(self, name):
        self.backups.ensure_dirs()
        (self.config.BACKUP_DIR / name).write_bytes(b"x")

    def test_update_reason_is_known(self):
        assert "update" in self.backups.VALID_REASONS
        assert self.backups.reason_label("update") == "Before update"

    def test_gift_reason_is_known(self):
        # Pod Programs › Gift backs the save up before sending (android_gift.send).
        assert "gift" in self.backups.VALID_REASONS
        assert self.backups.reason_label("gift") == "Gift"

    def test_ordinary_pruning_keeps_update_snapshots(self):
        self.write("backup_2026-10-15T10-00-00-000000_update.db")
        for i in range(self.config.BACKUP_RETENTION + 2):
            self.write(f"backup_2026-10-16T10-00-{i:02d}-000000_manual.db")
        self.backups.prune_to_last_n(self.config.BACKUP_RETENTION)
        names = [b.filename for b in self.backups.list_backups()]
        assert "backup_2026-10-15T10-00-00-000000_update.db" in names
        assert sum(1 for n in names if n.endswith("_manual.db")) == self.config.BACKUP_RETENTION
