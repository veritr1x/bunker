"""Exercise the trimming of Unity UI's pooled component lists."""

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
#include <time.h>
#define FIELD(obj, offset, type) (*(type *)((char *)(obj)+(offset)))
typedef const char Method;
typedef struct { char header[24]; size_t length; void *items[8]; } Array;
typedef struct { Array *items; int size; } List;
static Array large = {.length = 26313}, middle = {.length = 56}, small_items = {.length = 16}, in_use = {.length = 5000};
static List lists[4] = {{&middle, 0}, {&large, 0}, {&in_use, 3}, {&large, 0}};
static Array free_lists = {.length = 8, .items = {&lists[0], &lists[1], &lists[2], &lists[3]}}, type_args = {.length = 1};
static int stack_size = 3, made, trims, reads, supported = 1;
static char pool, stack, closed;
static size_t array_length(void *a) { return a ? ((Array *)a)->length : 0; }
static void *array_item(void *a, int i) { return ((Array *)a)->items[i]; }
static void *find_class(const char *ns, const char *name) { return (void *)name; }
static void *type_of(void *k) { return k; }
static Method *find_method(void *k, const char *name, int count, const char *type) { return name; }
static void *klass(void *obj) { return obj; }
static void assign(void *obj, void **at, void *value) { *at = value; }
static struct { void *(*object_class)(void *); void (*assign)(void *, void **, void *); } search_ui = {klass, assign};
static void *array_new(void *k, size_t n) { return &type_args; }
static void *field_named(void *k, const char *name) { assert(k == &closed); return (void *)name; }
static struct {
    void *(*array_new)(void *, size_t);
    void *(*class_get_field_from_name)(void *, const char *);
} il2cpp = {array_new, field_named};
static void *filter_ref(void *o, const char *name) {
    if (!o) return NULL;
    if (!strcmp(name, "m_Stack")) return &stack;
    if (!strcmp(name, "_array")) return &free_lists;
    return ((List *)o)->items;
}
static int filter_number(void *o, const char *name) { return o == &stack ? stack_size : ((List *)o)->size; }
static void *filter_invoke(Method *m, void *o, void **args) {
    if (!strcmp(m, "MakeGenericType")) {
        assert(!strcmp(o, "ListPool`1") && !strcmp(array_item(args[0], 0), "Component"));
        made++;
        return supported ? &closed : NULL;
    }
    assert(!strcmp(m, "set_Capacity") && *(int32_t *)args[0] == 16);
    ((List *)o)->items = &small_items;
    trims++;
    return NULL;
}
static void *class_of(void *type) { return type; }
static int inits;
static void class_init(void *k) { assert(k == &closed); inits++; }
static void static_get(void *field, void *out) { reads++; *(void **)out = &pool; }
#include "ui_lists.h"
int main(void) {
    ui_lists_tick(1000);  // the player has none of the calls: nothing happens
    assert(!made && !trims);
    memset(&ui_lists, 0, sizeof ui_lists);
    supported = 0; ui_lists.class_of = class_of; ui_lists.static_get = static_get; ui_lists.class_init = class_init;
    ui_lists_tick(1000); ui_lists_tick(2000);
    assert(made == 1 && !reads);  // looked for once
    memset(&ui_lists, 0, sizeof ui_lists);
    supported = 1; ui_lists.class_of = class_of; ui_lists.static_get = static_get; ui_lists.class_init = class_init;
    ui_lists_tick(1000);
    // The free oversized list only: not a normal one, one with items, or a place past the top of the stack.
    assert(trims == 1 && lists[1].items == &small_items);
    assert(lists[0].items == &middle && lists[2].items == &in_use && lists[3].items == &large);
    ui_lists_tick(1100);
    assert(reads == 1);
    ui_lists_tick(1300);
    assert(reads == 2 && trims == 1 && made == 2 && inits == 1);
    ui_lists.next = 0; ui_lists_frame();
    assert(reads == 3);
}
"""


@pytest.mark.skipif(not HAVE_CC, reason="requires a C compiler")
class TestUiLists:
    def test_only_free_oversized_lists_are_trimmed(self):
        cpp = Path(__file__).resolve().parents[1] / "app/src/main/cpp"
        with tempfile.TemporaryDirectory() as scratch:
            test = Path(scratch) / "lists.c"
            test.write_text(TEST, encoding="utf-8")
            binary = test.with_suffix(".out")
            subprocess.run(["cc", "-std=gnu11", "-O2", "-Wall", "-Werror", "-I", str(cpp), str(test), "-o", str(binary)], check=True)  # noqa: S603, S607
            subprocess.run([str(binary)], check=True)  # noqa: S603
