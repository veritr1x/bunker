"""Pod Programs → Summon rates. Needs fastapi and the prepared Tools sources (scripts/prepare.py)."""

import json
import tempfile
from pathlib import Path

import android_gacha
import pytest


class TestRates:
    @pytest.fixture(autouse=True)
    def rates_environment(self):
        self.gacha = android_gacha
        self.dir = tempfile.TemporaryDirectory()
        try:
            self.path = Path(self.dir.name) / "gacha_rates.json"
            yield
        finally:
            self.dir.cleanup()

    def test_missing_file_means_the_defaults(self):
        assert self.gacha.read_settings(self.path) == self.gacha.DEFAULTS

    def test_saved_rates_are_read_back(self):
        s = {**self.gacha.DEFAULTS, "fourStarPercent": 12.5, "featuredPercent": 100.0, "multiMinRarity": 4, "stepUpBoost": False}
        self.gacha.write_settings(s, self.path)
        assert json.loads(self.path.read_text())["fourStarPercent"] == 12.5
        assert self.gacha.read_settings(self.path) == s
        self.gacha.reset(self.path)
        assert not self.path.exists()

    def test_invalid_rates_are_refused_and_ignored(self):
        with pytest.raises(ValueError, match="must be at most 100%"):
            self.gacha.write_settings({**self.gacha.DEFAULTS, "fourStarPercent": 80.0, "threeStarPercent": 30.0}, self.path)
        self.path.write_text('{"fourStarPercent": 0, "multiMinRarity": 7}')
        assert self.gacha.read_settings(self.path) == self.gacha.DEFAULTS
        self.path.write_text("not json")
        assert self.gacha.read_settings(self.path) == self.gacha.DEFAULTS
