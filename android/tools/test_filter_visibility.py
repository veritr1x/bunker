"""When the in-game Filter button must stay out of the way."""

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[1] / "app/src/main/cpp/in_game_filter.h"
HAVE_CC = bool(shutil.which("cc"))

# Unity's hierarchy as the two checks see it: every node is its own transform,
# game object and component.
STUBS = r"""
#include <assert.h>
#include <stdint.h>
#include <string.h>
#define FIELD(obj, offset, type) (*(type *)((char *)(obj)+(offset)))
typedef const char Method;
typedef struct Node { const char *name; struct Node *parent, *child[8]; int count, active, message; } Node;
static struct { uint64_t header[2]; int value; } box;
static Method *m_component_tr="self", *m_component_go="self", *m_parent="parent", *m_child_count="count",
              *m_child="child", *m_active_self="active", *m_get_component="message";
static void *filter_invoke(Method *m, void *o, void **args) {
    Node *n=o;
    if (!n) return NULL;
    if (!strcmp(m,"parent")) return n->parent;
    if (!strcmp(m,"count")) { box.value=n->count; return &box; }
    if (!strcmp(m,"child")) return n->child[*(int *)args[0]];
    if (!strcmp(m,"active")) { box.value=n->active; return &box; }
    if (!strcmp(m,"message")) return n->message ? n : NULL;
    return n;
}
static int unboxed_bool(void *b) { return b && FIELD(b,16,int); }
static int named(void *o, const char *name) { return o && !strcmp(((Node *)o)->name,name); }
static void *find_class(const char *ns, const char *name) { return (void *)name; }
static void *type_of(void *k) { return k; }
static void add(Node *parent, Node *child) { child->parent=parent; parent->child[parent->count++]=child; }
"""

CHECKS = r"""
int main(void) {
    Node pages={"window_system"}, block={"block",.active=1}, home={"home",.active=1};
    Node subquests={"event_quest_top",.active=1}, quests={"quest_top",.active=1};
    add(&pages,&block); add(&pages,&home); add(&pages,&subquests);
    assert(!filter_covered(&subquests));
    add(&pages,&quests);  // the Quests menu, opened over a live Subquests page
    assert(filter_covered(&subquests) && !filter_covered(&quests));
    quests.active=0;      // a page being closed no longer covers anything
    assert(!filter_covered(&subquests));

    Node hud={"headupdisplay"}, top={"outgame_header",.active=1}, all={"all",.active=1}, buttons={"buttons",.active=1};
    Node footer={"footer",.active=1}, message={"mission_achievement",.active=1,.message=1};
    add(&hud,&top); add(&top,&all); add(&all,&buttons); add(&hud,&footer);
    assert(!filter_notified(&buttons));
    add(&hud,&message);
    assert(filter_notified(&buttons));
    message.active=0;
    assert(!filter_notified(&buttons));
    Node loose={"buttons",.active=1};
    assert(!filter_notified(&loose));
    return 0;
}
"""


@pytest.mark.skipif(not HAVE_CC, reason="requires a C compiler")
class TestFilterVisibility:
    def test_covered_pages_and_messages(self):
        source = SOURCE.read_text(encoding="utf-8")
        code = [
            re.search(rf"^static int {name}\(.*?^}}\n", source, re.MULTILINE | re.DOTALL)[0]
            for name in ("filter_covered", "filter_notified")
        ]
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            (root / "test.c").write_text(STUBS + "\n".join(code) + CHECKS, encoding="utf-8")
            subprocess.run(  # noqa: S603
                ["cc", "-std=gnu11", "-Wall", "-Werror", "-Wno-missing-field-initializers", str(root / "test.c"), "-o", str(root / "test")],  # noqa: S607
                check=True,
            )
            subprocess.run([str(root / "test")], check=True)  # noqa: S603
