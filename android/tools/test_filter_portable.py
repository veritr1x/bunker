"""Exercise the Unity filter independently of the player and the phone SDK."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from filter_catalog import generate


class PortableFilter(unittest.TestCase):
    @unittest.skipUnless(shutil.which("cc"), "requires a C compiler")
    def test_shared_catalog_and_matching(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            generate(ROOT / "android/summon-search.json", root / "filter_catalog.h")
            shutil.copyfile(ROOT / "android/app/src/main/cpp/filter_options.h", root / "filter_options.h")
            (root / "test.c").write_text(r"""
#include <assert.h>
#define BUNKER_FILTER_UNITY
#include "filter_options.h"

int main(void) {
    assert(FILTER_SIZE(filter_skin)==SKIN_COUNT);
    assert(FILTER_SIZE(filter_portraits)==FILTER_SIZE(filter_heroes));
    for (int i=0;i<FILTER_SIZE(filter_heroes);i++) {
        assert(filter_portraits[i]>0);
        if (!strcmp(filter_heroes[i],"2P")) assert(filter_portraits[i]==100001);
        if (!strcmp(filter_heroes[i],"Emil")) assert(filter_portraits[i]==1017);
    }
    for (int s=0;s<SKIN_COUNT;s++) {
        assert(filter_skin[s].size>32);
        assert(memcmp(filter_skin[s].png,"\x89PNG\r\n\x1a\n",8)==0);
    }
    const FilterTitle *all = filter_title("bunker_all");
    assert(all && !filter_title("no_such_banner"));
    int n = 1;
    for (const char *p = all->costumes; *p; ++p) n += *p == ',';
    assert(n == 280 && FILTER_SIZE(filter_traits) == n);
    for (int i = 0; i < n; ++i) {
        const FilterTrait *t = filter_traits+i;
        FilterChoice pick = {.hero=t->hero+1, .series=t->series+1, .weapon=1<<t->weapon};
        assert(filter_costume(&pick, all->costumes));
    }
    // Rion and Gayle cannot jointly satisfy a filter for Rion with a short sword.
    FilterChoice c = {.hero=filter_traits[0].hero+1, .weapon=1<<1};
    assert(!filter_costume(&c, "10100,10101"));
    c.weapon = 1<<5;
    assert(filter_costume(&c, "10100,10101"));
    FilterRow rows[] = {{.key="step_up_1",.name="festival",.id=44}, {.name="anniversary"}};
    rows[0].tags = filter_tags(PREMIUM_TAB, rows, 1);
    rows[1].tags = filter_tags(PREMIUM_TAB, rows+1, 2);
    int out[2];
    c = (FilterChoice){.tags=1|4|16, .query="fest #44"};
    assert(filter_indices(&c, PREMIUM_TAB, rows, 2, out)==1 && out[0]==0);
    strcpy(c.query, "Fest #44");
    assert(filter_indices(&c, PREMIUM_TAB, rows, 2, out)==1 && out[0]==0);
    c.tags = 2|4|16;
    assert(!filter_indices(&c, PREMIUM_TAB, rows, 2, out));
    c = (FilterChoice){.alpha=1};
    assert(filter_indices(&c, PREMIUM_TAB, rows, 2, out)==2 && out[0]==1);
    c.reverse = 1;
    assert(filter_indices(&c, PREMIUM_TAB, rows, 2, out)==2 && out[0]==0);
    FilterRow chapter = {.key="chapter_13"}, event = {.name="blazing gold vol. 2"};
    FilterRow quest = {.id=11};
    assert(filter_tags(CHAPTER_TAB, &chapter, 0)==(2|32));
    assert(filter_tags(EVENT_TAB, &event, 0)==(1|512|2048));
    assert(filter_tags(QUEST_TAB, &quest, 0)==(1|512));
    FilterRow groups[] = {{.tags=128|4|8}, {.tags=2|4|8}, {.tags=2|4|32}, {.tags=1|64|8}};
    c=(FilterChoice){.tags=128|2|4|8};
    assert(filter_indices(&c,PREMIUM_TAB,groups,4,out)==2 && out[0]==0 && out[1]==1);
    c.tags &= ~387; // All costs keeps the format and campaign constraints.
    assert(filter_indices(&c,PREMIUM_TAB,groups,4,out)==2);
    c=(FilterChoice){0};
    assert(filter_indices(&c,PREMIUM_TAB,groups,4,out)==4);
    return 0;
}
""", encoding="utf-8")
            subprocess.run(["cc", "-std=c11", "-Wall", "-Werror", "test.c", "-o", "test"], cwd=root, check=True)
            subprocess.run([str(root / "test")], cwd=root, check=True)


if __name__ == "__main__":
    unittest.main()
