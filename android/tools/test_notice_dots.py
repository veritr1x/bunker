"""Rules for Mama's notice dots (notice_dots_layout.c). Needs a host C compiler (cc)."""

import itertools
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

LAYOUT = Path(__file__).resolve().parents[1] / "app/src/main/cpp/notice_dots_layout.c"


@pytest.mark.skipif(not shutil.which("cc"), reason="needs a C compiler")
class TestNoticeDots:
    @pytest.fixture
    def run_c(self):
        def run(body):
            with tempfile.TemporaryDirectory() as folder:
                main, exe = Path(folder) / "main.c", Path(folder) / "main"
                main.write_text('#include <stdio.h>\n#include "notice_dots_layout.h"\nint main(void) {\n' + body + "\nreturn 0; }\n")
                subprocess.run(  # noqa: S603  # fixed test command
                    [  # noqa: S607  # PATH tool
                        "cc",
                        "-std=c11",
                        "-Wall",
                        "-Werror",
                        "-I",
                        str(LAYOUT.parent),
                        "-o",
                        str(exe),
                        str(main),
                        str(LAYOUT),
                    ],
                    check=True,
                )
                return subprocess.run([str(exe)], check=True, capture_output=True, text=True).stdout.split()  # noqa: S603  # fixed test command

        return run

    @pytest.fixture
    def follow(self, run_c):
        def follow_actives(count, slots, actives):
            actives_list = ", ".join(map(str, actives))
            loop = (
                f"int first = -1, a[] = {{{actives_list}}};\n"
                "for (unsigned i = 0; i < sizeof a / sizeof *a; i++) { "
                f"first = notice_dots_first({count}, a[i], {slots}, first); "
                'printf("%d ", first); }'
            )
            return [int(x) for x in run_c(loop)]

        return follow_actives

    def test_short_rows_are_whole(self, follow):
        assert follow(8, 10, [0, 5, 7]) == [0, 0, 0]

    def test_active_dot_stays_in_view_with_a_neighbour(self, follow):
        count, slots = 266, 10
        firsts = follow(count, slots, list(range(count)))
        for active, first in enumerate(firsts):
            assert 0 <= first <= count - slots
            assert first <= active < first + slots
            if first > 0:
                assert active >= first + 1
            if first + slots < count:
                assert active <= first + slots - 2

    def test_window_moves_one_dot_at_a_time(self, follow):
        firsts = follow(266, 10, list(range(40)))
        assert all(b - a in (0, 1) for a, b in itertools.pairwise(firsts))

    def test_wrapping_jumps_to_the_start(self, follow):
        assert follow(266, 10, [265, 0]) == [256, 0]

    def test_going_back_keeps_the_window_until_the_edge(self, follow):
        assert follow(266, 10, [20, 19, 18, 13, 12]) == [15, 15, 15, 12, 11]

    def test_slots_fit_the_notice(self, run_c):
        out = run_c(
            'printf("%d %d %d %d", notice_dots_slots(200, 18), notice_dots_slots(20, 18), '
            "notice_dots_slots(0, 18), notice_dots_slots(200, 0));"
        )
        assert out == ["10", "3", "0", "0"]
