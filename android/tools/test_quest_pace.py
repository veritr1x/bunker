"""Exercise the hooks that make the open Subquests list cheaper to draw."""

import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

HAVE_CC = bool(shutil.which("cc"))

TEST = r"""
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#define BUNKER_MOBILE_QUEST_ROWS
#define FIELD(obj, offset, type) (*(type *)((char *)(obj)+(offset)))
typedef struct { void *pointer; } Method;
typedef struct { void *klass, *monitor, *native; int sprite; float color[4]; float fill; } Graphic;
typedef struct { void *header[2]; uint8_t dragging; } Event;
static void *caster[200];
static int graphic_class, image_class, event_class, full, image_full, quick, rays;
static void graphic_apply(void *self, Method *m) { full++; }
static void image_apply(void *self, Method *m) { image_full++; }
static void raycast(void *self, void *event, void *results, Method *m) { rays++; }
static Method graphic_method = {(void *)graphic_apply}, image_method = {(void *)image_apply}, ray_method = {(void *)raycast}, vertices;
static struct { uint32_t list; } quest_rows;
static void *klass(void *obj) { return *(void **)obj; }
static struct { void *(*object_class)(void *); } search_ui = {klass};
static size_t size_of(void *k) { return sizeof(Graphic); }
static void *filter_invoke(Method *m, void *obj, void **args) { assert(m == &vertices); quick++; return NULL; }
static void *find_class(const char *ns, const char *name) {
    if (!strcmp(name, "Graphic")) return &graphic_class;
    if (!strcmp(name, "Image")) return &image_class;
    return !strcmp(name, "GraphicRaycaster") ? (void *)caster : &event_class;
}
static Method *find_method(void *k, const char *name, int count, const char *type) {
    if (!strcmp(name, "Raycast")) return &ray_method;
    if (!strcmp(name, "SetVerticesDirty")) return &vertices;
    return k == &image_class ? &image_method : &graphic_method;
}
static int find_offset(void *k, const char *name, size_t *at) {
    *at = k == &event_class ? offsetof(Event, dragging) : offsetof(Graphic, color);
    return 0;
}
#include "quest_pace.h"
static void animate(void *self, Method *m) { ((void (*)(void *, Method *))m->pointer)(self, m); }
static void cast(Event *e) { ((void (*)(void *, void *, void *, Method *))caster[60])(caster, e, NULL, &ray_method); }
int main(void) {
    caster[60] = (void *)raycast; caster[61] = &ray_method;
    quest_tint.size = size_of;
    Graphic image = {.klass = &image_class}, text = {.klass = &graphic_class};
    Event event = {{0}, 0};
    quest_rows.list = 1;
    quest_pace_bind();
    quest_pace_bind();  // a second visit must not hook the hooks
    // The first call and any change apart from the colour rebuild everything.
    animate(&image, &image_method);
    assert(image_full == 1 && !quick);
    for (int i = 0; i < 4; ++i) { image.color[i] = .5f; animate(&image, &image_method); }
    assert(image_full == 1 && quick == 4);
    image.fill = .3f; animate(&image, &image_method);
    image.sprite = 2; animate(&image, &image_method);
    assert(image_full == 3 && quick == 4);
    animate(&text, &graphic_method);
    text.color[3] = 1; animate(&text, &graphic_method);
    assert(full == 1 && quick == 5);
    // Presses still find their target; only a drag in progress does not look.
    cast(&event);
    event.dragging = 1; cast(&event);
    assert(rays == 1);
    // Other pages are left alone, and what they changed is not mistaken for a colour.
    quest_rows.list = 0;
    cast(&event);
    image.color[0] = 0; animate(&image, &image_method);
    assert(rays == 2 && image_full == 4 && quick == 5);
    quest_rows.list = 1;
    quest_pace_bind();
    animate(&image, &image_method);
    assert(image_full == 5 && quick == 5);
}
"""


@pytest.mark.skipif(not HAVE_CC, reason="requires a C compiler")
class TestQuestPace:
    def test_colours_and_drags_take_the_short_way_only_on_the_list(self):
        cpp = Path(__file__).resolve().parents[1] / "app/src/main/cpp"
        with tempfile.TemporaryDirectory() as scratch:
            test = Path(scratch) / "pace.c"
            test.write_text(TEST, encoding="utf-8")
            binary = test.with_suffix(".out")
            subprocess.run(["cc", "-std=c11", "-O2", "-Wall", "-Werror", "-I", str(cpp), str(test), "-o", str(binary)], check=True)  # noqa: S603, S607
            subprocess.run([str(binary)], check=True)  # noqa: S603
