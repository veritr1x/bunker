"""Rules for Mama's notice dots (notice_dots_layout.c). Needs a host C compiler (cc)."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

LAYOUT = Path(__file__).resolve().parents[1] / "app/src/main/cpp/notice_dots_layout.c"


@unittest.skipUnless(shutil.which("cc"), "needs a C compiler")
class NoticeDotsTest(unittest.TestCase):
    def run_c(self, body):
        with tempfile.TemporaryDirectory() as folder:
            main, exe = Path(folder) / "main.c", Path(folder) / "main"
            main.write_text('#include <stdio.h>\n#include "notice_dots_layout.h"\nint main(void) {\n' + body + "\nreturn 0; }\n")
            subprocess.run(["cc", "-std=c11", "-Wall", "-Werror", "-I", str(LAYOUT.parent), "-o", str(exe), str(main), str(LAYOUT)], check=True)
            return subprocess.run([str(exe)], check=True, capture_output=True, text=True).stdout.split()

    def follow(self, count, slots, actives):
        loop = "int first = -1, a[] = {%s};\nfor (unsigned i = 0; i < sizeof a / sizeof *a; i++) { first = notice_dots_first(%d, a[i], %d, first); printf(\"%%d \", first); }" % (
            ", ".join(map(str, actives)), count, slots)
        return [int(x) for x in self.run_c(loop)]

    def test_short_rows_are_whole(self):
        self.assertEqual(self.follow(8, 10, [0, 5, 7]), [0, 0, 0])

    def test_active_dot_stays_in_view_with_a_neighbour(self):
        count, slots = 266, 10
        firsts = self.follow(count, slots, list(range(count)))
        for active, first in enumerate(firsts):
            self.assertTrue(0 <= first <= count - slots)
            self.assertTrue(first <= active < first + slots)
            if first > 0: self.assertGreaterEqual(active, first + 1)
            if first + slots < count: self.assertLessEqual(active, first + slots - 2)

    def test_window_moves_one_dot_at_a_time(self):
        firsts = self.follow(266, 10, list(range(40)))
        self.assertTrue(all(b - a in (0, 1) for a, b in zip(firsts, firsts[1:])))

    def test_wrapping_jumps_to_the_start(self):
        self.assertEqual(self.follow(266, 10, [265, 0]), [256, 0])

    def test_going_back_keeps_the_window_until_the_edge(self):
        self.assertEqual(self.follow(266, 10, [20, 19, 18, 13, 12]), [15, 15, 15, 12, 11])

    def test_slots_fit_the_notice(self):
        out = self.run_c('printf("%d %d %d %d", notice_dots_slots(200, 18), notice_dots_slots(20, 18), '
                         'notice_dots_slots(0, 18), notice_dots_slots(200, 0));')
        self.assertEqual(out, ["10", "3", "0", "0"])


if __name__ == "__main__":
    unittest.main()
