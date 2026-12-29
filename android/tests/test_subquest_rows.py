"""Exercise the live mobile list code with a small Unity hierarchy in memory."""

import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

HAVE_CC = bool(shutil.which("cc"))


# The list's rows, art and badges as the row code sees them.
STUBS = r"""
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define FILTER_MAX 127
#define FIELD(obj, offset, type) (*(type *)((char *)(obj)+(offset)))
typedef const char Method;
typedef struct { uint64_t header[2]; void *alive; int enabled; } Object;
typedef struct { uint64_t header[2]; float value; } Opacity;
static Object list, view, content, root[FILTER_MAX], art[FILTER_MAX];
static Opacity on, off, inactive_on, inactive_off;
static uint8_t entered[FILTER_MAX];
static int animations;
static int index_now, scroll, handles, visits, last_button;
static void *objects[256], *k_rect = &view;
static Method *m_set_active="set", *m_component_go="go", *m_active_self="self", *m_get_component="component";
static void *hold_target(uint32_t h) { return objects[h]; }
static uint32_t hold(void *obj, int pinned) {
    for (int i=1; i<256; ++i) if (!objects[i]) {
        objects[i]=obj;
        handles++;
        return i;
    }
    return 0;
}
static void release(uint32_t h) { assert(objects[h]); objects[h]=NULL; --handles; }
static void *klass(void *obj) { return k_rect; }
static struct {
    int quest_index, applied, order[FILTER_MAX], quest_matches, repair_rows;
    int64_t check_title, finish_quest;
    void *(*target)(uint32_t);
    void (*release)(uint32_t);
    uint32_t (*hold)(void *, int);
    void *(*object_class)(void *);
} search_ui={.quest_index=-1,.target=hold_target,.release=release,.hold=hold,.object_class=klass};
static void *filter_field(void *o,const char *name) {
    if (!strcmp(name,"_isIn")) return &entered[(Object *)o-root];
    return &index_now;
}
static int filter_number(void *o,const char *name) { return -1; }
static void *filter_ref(void *o,const char *name) {
    if (!strcmp(name,"_activeCanvasGroup")) return o==&root[1] ? &inactive_on : &on;
    if (!strcmp(name,"_inactiveCanvasGroup")) return o==&root[1] ? &inactive_off : &off;
    if (!strcmp(name,"_viewPort")) return &view;
    if (!strcmp(name,"_content")) return &content;
    return o;
}
static void *filter_array(void *a,int *n) { *n=FILTER_MAX; return a; }
// Every row's art has two badges; the second has not come in yet.
typedef struct { uint64_t header[2]; Object *art; uint8_t shown; int replays; } Badge;
static Badge badges[FILTER_MAX][2];
static void *found[2];
static void *array_item(void *a,int i) {
    if (a==found) return found[i];
    last_button=i;
    return &root[i];
}
static size_t array_length(void *a) { return a==found ? 2 : 0; }
static void *find_class(const char *ns, const char *name) { return (void *)name; }
static int find_offset(void *k, const char *name, size_t *at) {
    if (strcmp(k,"BadgeBase") || strcmp(name,"_isIn")) return -1;
    *at=offsetof(Badge,shown);
    return 0;
}
static void *type_of(void *k) { return k; }
static Method *m_components="components", *m_child="child", *m_child_count="count";
static struct { uint64_t header[2]; union { int number; float place[2]; }; } box;
static Method *find_method(void *k,const char *name,int argc,void *p) { return name; }
static int named(void *go, const char *name) { return !strcmp(name,"contents"); }
static int unboxed_bool(void *p) { return ((Object *)p)->enabled; }
static int count(void *o);
static void *child(void *o,int i);
static void *filter_invoke(Method *m,void *o,void **args) {
    if (m==m_get_component) return o;
    if (!strcmp(m,"PlayInAnimationAsync")) {
        int slot=(int)((Object *)o-root);
        assert(!entered[slot] && !*(void **)args[0]);
        entered[slot]=1;
        animations++;
        return o;
    }
    if (!strcmp(m,"OnActive") || !strcmp(m,"OnInactive")) {
        if (o!=&root[3]) return NULL;  // also cover the simple alpha fallback
        on.value=!strcmp(m,"OnActive");
        off.value=1-on.value;
        return o;
    }
    if (m==m_set_active) ((Object *)o)->enabled=*(uint8_t *)args[0];
    if (m==m_components) {
        int i=(int)((Object *)o-art);
        assert(((Object *)o)->enabled);  // the game does nothing on a hidden badge
        found[0]=&badges[i][0]; found[1]=&badges[i][1];
        return found;
    }
    if (!strcmp(m,"ReplayAnimation")) ((Badge *)o)->replays++;
    if (m==m_child_count) { box.number=count(o); return &box; }
    if (m==m_child) return child(o,*(int *)args[0]);
    if (!strcmp(m,"get_anchoredPosition")) { box.place[1]=scroll; return &box; }
    if (!strcmp(m,"set_alpha")) ((Opacity *)o)->value=*(float *)args[0];
    return o;
}
static int filter_run(Method *m,void *o,void **args) { return filter_invoke(m,o,args)!=NULL; }
static int count(void *o) { return o==&content ? FILTER_MAX : 1; }
static void *child(void *o,int i) {
    visits++;
    if (o==&content) return &root[i];
    return &art[(Object *)o-root];
}
static void rect(void *o,float *b) {
    b[1]=o==&view ? -80 : -10;
    b[3]=o==&view ? 80 : 10;
}
static void position(void *o,float *v) {
    v[1]=scroll-(o==&content?0:10*((Object *)o-root));
}
static void local(void *o,const float *p,float *v) { v[1]=p[1]; }
#include "ui/subquest_rows.h"
"""

PHONE = r"""
int main(void) {
    quest_rows.child=child; quest_rows.count=count; quest_rows.rect=rect;
    quest_rows.local=local; quest_rows.position=position;
    content.alive=view.alive=list.alive=&list;
    for (int i=0;i<FILTER_MAX;i++) {
        art[i].alive=&art[i];
        badges[i][0].shown=1;
        root[i].enabled=art[i].enabled=1;
    }
    art[70].enabled=0;  // already hidden by the game
    quest_rows_bind(&list,FILTER_MAX,0);
    for (int t=1;t<=20;t++) quest_rows_tick(t*100);
    assert(visits==0);
    quest_rows_tick(2100);
    assert(handles==9);  // one list and at most eight newly hidden children
    for (int t=22;t<45;t++) quest_rows_tick(t*100);
    int idle=visits;
    quest_rows_tick(4600);
    assert(visits==idle && art[7].enabled && !art[126].enabled);
    scroll=1190;
    quest_rows_tick(4700);
    assert(art[126].enabled && art[0].enabled && !art[20].enabled);
    // Rows that come back play their badges again. The ones that never left do not.
    assert(badges[126][0].replays==1 && badges[126][1].replays==0);
    assert(badges[0][0].replays==0 && badges[20][0].replays==0);
    for (int i=0;i<FILTER_MAX;i++) assert(root[i].enabled);
    index_now=126;
    quest_check_title(&list,index_now,4800);
    assert(on.value==0);
    quest_check_title(&list,index_now,5400);
    assert(last_button==126 && on.value==1);
    on.value=0; off.value=1;
    quest_check_title(&list,3,5500);
    quest_check_title(&list,3,6100);
    assert(on.value==1 && off.value==0);  // tap during entrance
    // Applying a filter can interrupt the entrance of an unselected row.
    // Keep its button clickable and restore the inactive title, not a selection.
    search_ui.repair_rows=1; search_ui.quest_matches=2;
    search_ui.order[0]=3; search_ui.order[1]=1;
    search_ui.quest_index=-1;
    quest_check_title(&list,3,6200);
    assert(!inactive_off.value);
    quest_check_title(&list,3,6800);
    assert(inactive_off.value==1 && !inactive_on.value);
    assert(!search_ui.repair_rows && on.value==1);
    // A tab skipped by PlayIn needs its real entrance, not an alpha write.
    void *rows[]={&root[0],&root[1],&root[2],&root[3]};
    entered[3]=1;
    quest_enter_rows(rows,search_ui.order,2);
    quest_enter_rows(rows,search_ui.order,2);
    assert(animations==1 && entered[1] && entered[3] && !entered[0] && !entered[2]);
    int played=badges[60][0].replays;
    quest_rows_bind(NULL,0,6200);
    assert(handles==0 && badges[60][0].replays==played);  // a page being left has nothing to play
    for (int i=0;i<FILTER_MAX;i++) assert(art[i].enabled==(i!=70));
}
"""

DESKTOP = r"""
int main(void) {
    content.alive=list.alive=&list;
    for (int i=0;i<FILTER_MAX;i++) {
        art[i].alive=&art[i];
        root[i].enabled=1;
        art[i].enabled=i<10;
        badges[i][0].shown=1;
    }
    quest_rows_watch(&list,FILTER_MAX,1000);
    for (int i=0;i<FILTER_MAX;i++) assert(!badges[i][0].replays);
    // The player shows row 40 and hides row 3 as the list scrolls.
    scroll=300; art[40].enabled=1; art[3].enabled=0;
    quest_rows_watch(&list,FILTER_MAX,1080);
    quest_rows_watch(&list,FILTER_MAX,1160);
    assert(badges[40][0].replays==1 && !badges[40][1].replays && !badges[3][0].replays);
    // Back at row 3. Nothing is searched once the list has rested.
    scroll=0; art[3].enabled=1;
    quest_rows_watch(&list,FILTER_MAX,9000);
    assert(badges[3][0].replays==1);
    int idle=visits;
    quest_rows_watch(&list,FILTER_MAX,9600);
    assert(visits==idle);
    // A filter reorders the rows; each badge is still followed by its own row.
    search_ui.applied=1; search_ui.quest_matches=FILTER_MAX;
    for (int i=0;i<FILTER_MAX;i++) search_ui.order[i]=i;
    scroll=10; art[90].enabled=1;
    quest_rows_watch(&list,FILTER_MAX,9700);
    assert(badges[90][0].replays==1 && badges[40][0].replays==1);
}
"""


@pytest.mark.skipif(not HAVE_CC, reason="requires a C compiler")
class TestSubquestRows:
    def run_c(self, main, *flags):
        cpp = Path(__file__).resolve().parents[2] / "native"
        with tempfile.TemporaryDirectory() as scratch:
            test = Path(scratch) / "rows.c"
            test.write_text(STUBS + main, encoding="utf-8")
            binary = test.with_suffix(".out")
            subprocess.run(["cc", "-std=c11", "-O2", *flags, "-I", str(cpp), str(test), "-o", str(binary)], check=True)  # noqa: S603, S607
            subprocess.run([str(binary)], check=True)  # noqa: S603

    def test_switch_scroll_reset_and_leave(self):
        self.run_c(PHONE, "-D__ANDROID__=1")

    def test_desktop_rows_shown_again_play_their_badges(self):
        self.run_c(DESKTOP)
