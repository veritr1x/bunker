"""Hard enemies applied before main-story fights with a fixed party were left out is rebuilt at the next start
(android_challenges.reapply_texts, which the launchers call before the server starts)."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app/src/main/python"))
import android_challenges  # noqa: E402


class StoryEnemies(unittest.TestCase):
    def rebuilt(self, applied):
        with tempfile.TemporaryDirectory() as folder:
            master = Path(folder) / "master.bin.e"
            master.write_bytes(b"master")
            import android_runtime
            from web import config
            want = {"hardEnemies": applied["hardEnemies"], "weaknessOnly": False, "slowSkills": False,
                    "fixedStoryParties": True, "texts": ""}
            with mock.patch.object(config, "find_master_data_bin", lambda: master), \
                    mock.patch.object(android_runtime, "fingerprint", lambda path: "sha"), \
                    mock.patch.object(android_challenges, "_settings", lambda: {"hardEnemies": applied["hardEnemies"]}), \
                    mock.patch.object(android_challenges, "wanted", lambda settings: want), \
                    mock.patch.object(android_challenges, "applied_challenges",
                                      lambda: {**android_challenges.NONE_APPLIED, "master": "sha", **applied}), \
                    mock.patch.object(android_challenges, "reapply") as reapply:
                return android_challenges.reapply_texts(), reapply.called

    def test_an_older_multiplier_is_rebuilt_once(self):
        self.assertEqual(self.rebuilt({"hardEnemies": 2}), (True, True))
        self.assertEqual(self.rebuilt({"hardEnemies": 2, "fixedStoryParties": True}), (False, False))

    def test_no_multiplier_needs_no_rebuild(self):
        self.assertEqual(self.rebuilt({"hardEnemies": 1}), (False, False))

    def test_the_new_state_records_the_fixed_parties(self):
        with mock.patch.object(android_challenges, "_words", lambda: {}):
            self.assertIs(android_challenges.wanted({"hardEnemies": 2})["fixedStoryParties"], True)


if __name__ == "__main__":
    unittest.main()
