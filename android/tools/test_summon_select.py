"""The Select box beside "1 time" on Bunker's All in One (summon_select.h): what it says and which taps are its own.

The game's side is a stand-in; the box itself was tried in the game.
"""

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[1] / "app/src/main/cpp/summon_select.h"
NAMES = ("bunker_select_directory", "select_target", "select_read_label", "select_tap")

STUBS = r"""
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#define FIELD(obj, offset, type) (*(type *)((char *)(obj)+(offset)))
typedef const char Method;
typedef struct { void *header[2], *alive; int active; char text[128]; } Object;
static char select_label_path[4096];
static struct { Method *rates; uint32_t box, page; void *title, *label; int64_t stamp; } select_box = {.rates = "OpenGachaRate"};
static Object objects[3], title, label;
static int opened;
static void *target(uint32_t handle) { return &objects[handle]; }
static struct { void *(*target)(uint32_t); } search_ui = {target};
static void select_text(void *text, const char *value) { snprintf(((Object *)text)->text, 128, "%s", value); }
static int filter_active(void *page) { return ((Object *)page)->active; }
static void *filter_invoke(Method *m, void *o, void **args) {
    (void)args;
    assert(!strcmp(m, "OpenGachaRate") && o == &objects[2]);
    opened++;
    return NULL;
}
"""

CHECKS = r"""
static void put(const char *path, const char *text) {
    FILE *f = fopen(path, "wb");
    assert(f);
    fputs(text, f);
    fclose(f);
}
static void says(const char *a, const char *b) {
    select_read_label();
    if (strcmp(title.text, a) || strcmp(label.text, b)) { printf("%s | %s\n", title.text, label.text); assert(0); }
}
int main(int argc, char **argv) {
    char path[4200];
    assert(argc == 2);
    snprintf(path, sizeof path, "%s/all-in-one.txt", argv[1]);
    select_box.title = &title; select_box.label = &label;
    put(path, "Old\nEarlier game\n");
    bunker_select_directory(argv[1]);
    says("Select", "…");                       // an earlier game's label is gone
    put(path, "Select\nEverything\n");
    says("Select", "Everything");
    put(path, "Choisir\nKain\xc3\xa9 \xc2\xb7 2\n");
    says("Choisir", "Kain\xc3\xa9 \xc2\xb7 2");
    put(path, "Select\nFox\n"); says("Select", "Fox");
    put(path, "Select\nGun\n"); says("Select", "Gun");  // the same size within a second
    title.text[0] = 0; select_read_label(); assert(!title.text[0]);  // unchanged: the text is left alone
    put(path, ""); says("Select", "…");

    assert(!select_tap(&objects[1]));          // no box yet
    select_box.box = 1; select_box.page = 2;
    assert(!select_tap(&objects[1]));          // destroyed by Unity
    objects[1].alive = objects[2].alive = &title; objects[2].active = 1;
    assert(!select_tap(&title) && !opened);    // the Bunker button's tap
    assert(select_tap(&objects[1]) && opened == 1);
    objects[2].active = 0;                     // the summon screen is closing
    assert(select_tap(&objects[1]) && opened == 1);
    return 0;
}
"""


@pytest.mark.skipif(not shutil.which("cc"), reason="requires a C compiler")
def test_label_and_taps():
    source = SOURCE.read_text(encoding="utf-8")
    code = [re.search(rf"^(?:static )?(?:int|void) \*?{name}\(.*?^}}\n", source, re.MULTILINE | re.DOTALL)[0] for name in NAMES]
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        (root / "save").mkdir()
        (root / "test.c").write_text(STUBS + "\n".join(code) + CHECKS, encoding="utf-8")
        subprocess.run(["cc", "-std=gnu11", "-Wall", "-Werror", str(root / "test.c"), "-o", str(root / "test")], check=True)  # noqa: S603, S607
        subprocess.run([str(root / "test"), str(root / "save")], check=True)  # noqa: S603
