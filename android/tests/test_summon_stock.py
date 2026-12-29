"""The game's short button submits one request. The long one always asks for tens."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[2] / "native/ui/summon_stock.h"
CC = shutil.which("cc") or shutil.which("gcc")


@pytest.mark.skipif(not CC, reason="requires a C compiler")
def test_chapter_buttons(tmp_path):
    source = SOURCE.read_text(encoding="utf-8")
    batch = re.search(r"^static int chapter_batch\(.*?^}\n", source, re.MULTILINE | re.DOTALL)[0]
    checks = r"""
#include <assert.h>
int main(void) {
    assert(chapter_batch(56, 1) == 50);
    assert(chapter_batch(6, 0) == 6);
    for (int left = 0; left <= 100; left++) {
        int small = chapter_batch(left, 0), large = chapter_batch(left, 1);
        if (left < 2 || left == 100) {
            assert(!small && !large);  // Only the game's own controls
            continue;
        }
        assert(small == (left < 10 ? left : 10));
        if (left < 20) assert(!large);
        else assert(large > small && large <= left && large % 10 == 0 && left - large < 10);
    }
    return 0;
}
"""
    test, exe = tmp_path / "batch.c", tmp_path / "batch.exe"
    test.write_text(batch + checks, encoding="utf-8")
    subprocess.run([CC, "-std=gnu11", "-Wall", "-Werror", str(test), "-o", str(exe)], check=True)  # noqa: S603
    subprocess.run([str(exe)], check=True)  # noqa: S603
