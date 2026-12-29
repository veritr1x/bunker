"""Filter visibility, including shop tabs retained through inventory changes."""

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[2] / "native/ui/in_game_filter.h"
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
static Node *windows;
#define FILTER_MAX 8
static void *object_class(void *obj) { return obj; }
static const char *class_name(void *cls) { return "RectTransform"; }
static struct {
    Method *find_go, *change, *scroll, *rebuild;
    void *(*object_class)(void *);
    const char *(*class_name)(void *);
    int shop_refresh, applied, order[FILTER_MAX], quest_index, quest_matches, repair_rows;
    int64_t next, finish_quest;
} search_ui={"find","change","scroll","layout",object_class,class_name};
static Node buttons[FILTER_MAX];
static int selected;
static void quest_enter_rows(void **objects,const int *indices,int len) {
    for (int i=0;i<len;++i) assert(((Node *)objects[indices[i]])->active);
}
static Method *m_sibling="move", *m_set_active="show";
static int quest_selected(void *list, void *page) { return selected; }
static void *filter_ref(void *o,const char *field) { return !strcmp(field,"_content") ? o : buttons; }
static void *filter_array(void *a,int *n) { *n=FILTER_MAX; return a; }
static void *array_item(void *a,int i) { return (Node *)a+i; }
static void *string_new(const char *s) { return (void *)s; }
static struct { void *(*string_new)(const char *); } il2cpp={string_new};
static Method *m_go_tr="self";
static Method *m_component_tr="self", *m_component_go="self", *m_parent="parent", *m_child_count="count",
              *m_child="child", *m_active_self="active", *m_get_component="message";
static void *filter_invoke(Method *m, void *o, void **args) {
    Node *n=o;
    if (!strcmp(m,"find")) return !strcmp(args[0],"/containers/window_system") ? windows : NULL;
    if (!n) return NULL;
    if (!strcmp(m,"parent")) return n->parent;
    if (!strcmp(m,"count")) { box.value=n->count; return &box; }
    if (!strcmp(m,"child")) return n->child[*(int *)args[0]];
    if (m==m_set_active) n->active=*(uint8_t *)args[0];
    if (m==search_ui.change) selected=*(int *)args[0];
    if (m==m_sibling) {
        int dest=*(int *)args[0], from=0;
        Node **row=n->parent->child;
        while (row[from]!=n) ++from;
        assert(from>dest);
        memmove(row+dest+1,row+dest,(from-dest)*sizeof(*row));
        row[dest]=n;
    }
    if (!strcmp(m,"active")) { box.value=n->active; return &box; }
    if (!strcmp(m,"message")) return n->message==(strstr(args[0],"MomPromotion") ? 2 : 1) ? n : NULL;
    return n;
}
static int unboxed_bool(void *b) { return b && FIELD(b,16,int); }
static int named(void *o, const char *name) { return o && !strcmp(((Node *)o)->name,name); }
static void *find_class(const char *ns, const char *name) { return (void *)name; }
static void *type_of(void *k) { return k; }
static void add(Node *parent, Node *child) { child->parent=parent; parent->child[parent->count++]=child; }
"""

CHECKS = r"""
static void purchase_refresh(void) {
    Node list={"content"};
    int sorted[]={7,2,4}, all[FILTER_MAX];
    for (int i=0;i<FILTER_MAX;i++) {
        add(&list,&buttons[i]);
        buttons[i].active=1;
        all[i]=i;
    }
    selected=4;
    assert(filter_vertical(NULL,&list,sorted,3,FILTER_MAX,0)==1 && selected==7);
    // A purchase replaces the data and clears the cached order. The same
    // buttons remain in their filtered positions, with one now inactive.
    selected=2;
    search_ui.shop_refresh=1;
    memset(search_ui.order,0,sizeof search_ui.order);
    buttons[4].active=0;
    for (int pass=0;pass<2;pass++) {
        assert(filter_vertical(NULL,&list,sorted,3,FILTER_MAX,0)==1 && selected==2);
        for (int i=0;i<FILTER_MAX;i++) {
            assert(list.child[i]->active==(i<3));
            if (i<3) assert(list.child[i]==&buttons[sorted[i]]);
        }
    }
    search_ui.shop_refresh=0;
    assert(filter_vertical(NULL,&list,all,FILTER_MAX,FILTER_MAX,1)==1 && selected==2);
    for (int i=0;i<FILTER_MAX;i++) assert(list.child[i]==&buttons[i] && buttons[i].active);
}

int main(void) {
    purchase_refresh();
    Node pages={"window_system"}, block={"block",.active=1}, home={"home",.active=1};
    Node subquests={"event_quest_top",.active=1}, quests={"quest_top",.active=1};
    add(&pages,&block); add(&pages,&home); add(&pages,&subquests);
    windows=&pages;
    assert(filter_front_window(NULL)==&subquests);
    assert(!filter_front_window(&subquests));
    add(&pages,&quests);  // the Quests menu, opened over a live Subquests page
    assert(filter_front_window(&subquests)==&quests && !filter_front_window(&quests));
    quests.active=0;      // a page being closed no longer covers anything
    assert(!filter_front_window(&subquests));
    Node exchange={"shop_exchange",.active=1}, summons={"gacha_top_collection",.active=1};
    add(&pages,&exchange); add(&pages,&summons);
    assert(filter_front_window(&subquests)==&summons && filter_front_window(&exchange)==&summons);
    summons.active=0;
    assert(filter_front_window(&subquests)==&exchange);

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

    assert(!filter_film(&buttons));  // a message is not a movie
    Node film={"mom_promotion",.active=1,.message=2};
    add(&hud,&film);
    assert(filter_film(&buttons) && !filter_notified(&buttons));
    film.active=0;
    assert(!filter_film(&buttons));
    return 0;
}
"""


@pytest.mark.skipif(not HAVE_CC, reason="requires a C compiler")
class TestFilterVisibility:
    def test_shop_refresh_covered_pages_and_messages(self):
        source = SOURCE.read_text(encoding="utf-8")
        code = [
            re.search(rf"^static (?:int |void \*){name}\(.*?^}}\n", source, re.MULTILINE | re.DOTALL)[0]
            for name in ("filter_front_window", "filter_passing", "filter_notified", "filter_film", "filter_vertical")
        ]
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            (root / "test.c").write_text(STUBS + "\n".join(code) + CHECKS, encoding="utf-8")
            subprocess.run(  # noqa: S603
                ["cc", "-std=gnu11", "-Wall", "-Werror", "-Wno-missing-field-initializers", str(root / "test.c"), "-o", str(root / "test")],  # noqa: S607
                check=True,
            )
            subprocess.run([str(root / "test")], check=True)  # noqa: S603


# The summon screen's view as the Skills check sees it: two faders, and three parts with a place.
SKILLS = r"""
#include <assert.h>
#include <stdint.h>
#include <string.h>
#define FIELD(obj, offset, type) (*(type *)((char *)(obj)+(offset)))
typedef const char Method;
typedef struct { float alpha; } Fader;
typedef struct { float x; } Part;
typedef struct { Fader *movie, *collection; Part *words, *bonus, *rates; } View;
typedef struct { View *view; } Page;
static struct { uint64_t header[2]; float value; } box;
static Method *m_component_tr="self";
static void *find_class(const char *ns, const char *name) { return (void *)name; }
static Method *find_method(void *k, const char *name, int args, void *types) { return name; }
static void *filter_invoke(Method *m, void *o, void **args) {
    if (!strcmp(m,"self")) return o;
    box.value=!strcmp(m,"get_alpha") ? ((Fader *)o)->alpha : ((Part *)o)->x;
    return &box;
}
static void *filter_ref(void *o, const char *name) {
    if (!o) return NULL;
    if (!strcmp(name,"_view")) return ((Page *)o)->view;
    if (!strcmp(name,"_promotionMovieCanvasGroup")) return ((View *)o)->movie;
    if (!strcmp(name,"_collectionBonusButtonCanvasGroup")) return ((View *)o)->collection;
    if (!strcmp(name,"_momText")) return ((View *)o)->words;
    if (!strcmp(name,"_collectionBonusButton")) return ((View *)o)->bonus;
    if (!strcmp(name,"_rateInfoButton")) return ((View *)o)->rates;
    return NULL;
}
"""

SKILLS_CHECKS = r"""
int main(void) {
    Fader movie={0}, collection={1};
    Part words={5}, bonus={-3}, rates={4};
    View view={&movie,&collection,&words,&bonus,&rates};
    assert(filter_skills(&view)==0);   // no promotion movie: the middle place is free
    movie.alpha=.3f;                   // Skills fades in with the row
    assert(filter_skills(&view)==1);   // Mama's words hang under Rates: under Collection
    words.x=-2;                        // a wide phone: they hang under Collection
    assert(filter_skills(&view)==3);
    view.words=NULL;                   // nothing to go by
    assert(filter_skills(&view)==1);
    collection.alpha=0;                // a summon without a Collection bonus
    assert(filter_skills(&view)==2);
    view.movie=NULL;
    assert(filter_skills(&view)==0 && filter_skills(NULL)==0);
    return 0;
}
"""


@pytest.mark.skipif(not HAVE_CC, reason="requires a C compiler")
class TestFilterBesideSkills:
    def test_skills_takes_the_middle_place(self):
        source = SOURCE.read_text(encoding="utf-8")
        code = [
            re.search(rf"^static int {name}\(.*?^}}\n", source, re.MULTILINE | re.DOTALL)[0]
            for name in ("filter_fading_in", "filter_across", "filter_skills")
        ]
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            (root / "test.c").write_text(SKILLS + "\n".join(code) + SKILLS_CHECKS, encoding="utf-8")
            subprocess.run(  # noqa: S603
                ["cc", "-std=gnu11", "-Wall", "-Werror", "-Wno-missing-field-initializers", str(root / "test.c"), "-o", str(root / "test")],  # noqa: S607
                check=True,
            )
            subprocess.run([str(root / "test")], check=True)  # noqa: S603
