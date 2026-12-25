"""Hard enemies applied before main-story fights with a fixed party are rebuilt at the next start.

The rebuild runs in android_challenges.reapply_texts, which the launchers call before the server starts.
"""

import tempfile
from pathlib import Path

import android_challenges
import android_runtime
from lunar_base.web import config


class TestStoryEnemies:
    def rebuilt(self, monkeypatch, applied):
        with tempfile.TemporaryDirectory() as folder:
            master = Path(folder) / "master.bin.e"
            master.write_bytes(b"master")
            want = {
                "hardEnemies": applied["hardEnemies"],
                "weaknessOnly": False,
                "slowSkills": False,
                "fixedStoryParties": True,
                "texts": "",
            }
            reapplied = []

            def reapply():
                reapplied.append(True)

            monkeypatch.setattr(config, "find_master_data_bin", lambda: master)
            monkeypatch.setattr(android_runtime, "fingerprint", lambda path: "sha")
            monkeypatch.setattr(android_challenges, "_settings", lambda: {"hardEnemies": applied["hardEnemies"]})
            monkeypatch.setattr(android_challenges, "wanted", lambda settings: want)
            monkeypatch.setattr(
                android_challenges, "applied_challenges", lambda: {**android_challenges.NONE_APPLIED, "master": "sha", **applied}
            )
            monkeypatch.setattr(android_challenges, "reapply", reapply)
            return android_challenges.reapply_texts(), bool(reapplied)

    def test_an_older_multiplier_is_rebuilt_once(self, monkeypatch):
        assert self.rebuilt(monkeypatch, {"hardEnemies": 2}) == (True, True)
        assert self.rebuilt(monkeypatch, {"hardEnemies": 2, "fixedStoryParties": True}) == (False, False)

    def test_no_multiplier_needs_no_rebuild(self, monkeypatch):
        assert self.rebuilt(monkeypatch, {"hardEnemies": 1}) == (False, False)

    def test_the_new_state_records_the_fixed_parties(self, monkeypatch):
        monkeypatch.setattr(android_challenges, "_words", dict)
        assert android_challenges.wanted({"hardEnemies": 2})["fixedStoryParties"] is True
