"""build_info.check_game_dex: the builder refuses a game APK whose dex files Android would not all load."""
import io
import unittest
import zipfile

import build_info

DEX = b"dex\n035\0" + b"\0" * 104  # a header's worth: what the check reads


def apk(entries):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        for name, body in entries.items():
            z.writestr(name, body)
    return zipfile.ZipFile(data)


class GameDex(unittest.TestCase):
    def refused(self, entries):
        with self.assertRaises(RuntimeError) as caught:
            build_info.check_game_dex(apk(entries))
        self.assertIn("Not an original game APK", str(caught.exception))
        return str(caught.exception)

    def test_original_layout_passes(self):
        self.assertEqual(build_info.check_game_dex(apk({"classes.dex": DEX, "classes2.dex": DEX, "classes3.dex": DEX, "lib/x.so": b"l"})), 3)

    def test_more_than_nine_dex_files_pass(self):
        names = ["classes.dex"] + ["classes%d.dex" % n for n in range(2, 12)]
        self.assertEqual(build_info.check_game_dex(apk({n: DEX for n in names})), 11)

    def test_zero_filled_dex_is_refused(self):
        # A re-packed APK seen in the wild: Android stops loading at such a file, so a launcher added after it never loads.
        message = self.refused({"classes.dex": DEX, "classes2.dex": b"\0" * 4096})
        self.assertIn("classes2.dex", message)

    def test_truncated_dex_is_refused(self):
        self.assertIn("classes2.dex", self.refused({"classes.dex": DEX, "classes2.dex": DEX[:100]}))

    def test_gap_in_numbering_is_refused(self):
        self.assertIn("classes3.dex", self.refused({"classes.dex": DEX, "classes2.dex": DEX, "classes4.dex": DEX}))

    def test_misnamed_dex_is_refused(self):
        self.assertIn("classes1.dex", self.refused({"classes.dex": DEX, "classes1.dex": DEX, "classes2.dex": DEX}))

    def test_no_dex_is_refused(self):
        self.refused({"lib/x.so": b"l"})


if __name__ == "__main__":
    unittest.main()
