"""The per-frame entry of controller_actions.c for hosts that call it themselves.

It replaces the EventSystem.Update hook for Windows and Linux players. Runs against a game that has no classes: what is checked is that presses are taken, dropped or ignored at the right time. Needs a host C compiler (cc).
"""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

CPP = Path(__file__).resolve().parents[2] / "native"

# A game with nothing in it: every lookup finds nothing, and each lookup of a class is counted.
HARNESS = r"""
#include <stdio.h>
#include <string.h>
#include <stdint.h>
#include <stddef.h>
#include "input/controller_actions.h"
static int lookups, domains;
static void *domain_get(void) { ++domains; return (void *)1; }
static void *one_assembly[] = {(void *)2};
static void **domain_get_assemblies(void *d, size_t *n) { (void)d; *n = 1; return one_assembly; }
static void *assembly_get_image(void *a) { (void)a; return (void *)3; }
static void *class_from_name(void *i, const char *ns, const char *name) { (void)i; (void)ns; (void)name; ++lookups; return NULL; }
static void *nothing(void) { return NULL; }
static uintptr_t zero(void) { return 0; }
static void *resolve(const char *name) {
    if (!strcmp(name, "il2cpp_domain_get")) return (void *)domain_get;
    if (!strcmp(name, "il2cpp_domain_get_assemblies")) return (void *)domain_get_assemblies;
    if (!strcmp(name, "il2cpp_assembly_get_image")) return (void *)assembly_get_image;
    if (!strcmp(name, "il2cpp_class_from_name")) return (void *)class_from_name;
    if (!strcmp(name, "il2cpp_array_length") || !strcmp(name, "il2cpp_array_object_header_size")) return (void *)zero;
    return (void *)nothing;
}
static void *missing(const char *name) { (void)name; return NULL; }
int main(void) {
%s
return 0; }
"""


# A game with every class but nothing in it: each class is found (and each lookup counted by name), each method
# runs and answers zero, FindObjectsOfType finds no object, and the current EventSystem and its raycast exist.
# Enough for a frame to get past finding the EventSystem and to act on presses, so what each press looks up
# shows what it did.
WORLD = r"""
#include <stdio.h>
#include <stdlib.h>
#include <sys/stat.h>
#include <string.h>
#include <stdint.h>
#include <stddef.h>
#include <unistd.h>
#include "input/controller_actions.h"
typedef struct { void *pointer; } Method;
static struct Kind { const char *name; int count; } looked[256];
static int kinds;
static int lookups(const char *name) {
    for (int i = 0; i < kinds; i++) if (!strcmp(looked[i].name, name)) return looked[i].count;
    return 0;
}
static char zeros[64], box[64], array[64];
// Startup only: the splash is replaced by the title, then the movie table loads.
static int opening, title, loaded, hidden, taps, movies;
static char splash, canvas, table, yes = 1, movie[2];
static void *screen[] = {&splash}, *rows[] = {movie, movie + 1};
static char news_table, daily, introduction, header, gift, mission, action, roulette;
static int badges_gone, badge_queries;
static void *news_rows[] = {&daily, &introduction}, *actions[] = {&action};
static int announcements, introductions, counts, buttons, unexpected;
static char context, mission_context;
static int32_t *observer, sale_writes;
// Unity's own controller and keyboard navigation (EventSystem), and how often it was switched off.
static uint8_t navigation = 1;
static int navigation_off;
static uintptr_t length(void *a) {
    if (a == screen || a == actions) return 1;
    return a == rows || a == news_rows ? 2 : 0;
}
static void *domain_get(void) { return (void *)1; }
static void *one_assembly[] = {(void *)2};
static void **domain_get_assemblies(void *d, size_t *n) { (void)d; *n = 1; return one_assembly; }
static void *assembly_get_image(void *a) { (void)a; return (void *)3; }
static void *class_from_name(void *i, const char *ns, const char *name) {
    (void)i; (void)ns;
    for (int k = 0; k < kinds; k++) if (!strcmp(looked[k].name, name)) { looked[k].count++; return &looked[k]; }
    looked[kinds].name = name; looked[kinds].count = 1;
    return &looked[kinds++];
}
static Method methods[16];
static int next_method;
static Method *method_from_name(void *k, const char *name, int count) {
    (void)k; (void)count;
    Method *m = &methods[next_method++ & 15];
    m->pointer = (void *)name;
    return m;
}
static void *field_from_name(void *k, const char *name) { (void)k; return (void *)name; }
static void field_get_value(void *obj, void *f, void *out) {
    if (obj == &table && !strcmp(f, "data")) *(void **)out = rows;
    if (!strcmp(f, "m_CachedPtr"))
        *(void **)out = badges_gone && (obj == &gift || obj == &mission) ? NULL : obj;
    if (obj == &news_table && !strcmp(f, "data")) *(void **)out = news_rows;
    if (!strcmp(f, "<DokanType>k__BackingField")) *(int *)out = obj == &daily ? 1 : 3;
    if (obj == &header && !strcmp(f, "_giftBadge")) *(void **)out = &gift;
    if (obj == &header && !strcmp(f, "_missionBadge")) *(void **)out = &mission;
    if (obj == &action && !strcmp(f, "_rouletteRewardButton")) *(void **)out = &roulette;
    if (obj == &context && !strcmp(f, "<Mission>k__BackingField")) *(void **)out = &mission_context;
    if (obj == &mission_context && !strcmp(f, "<Observer>k__BackingField")) *(void **)out = observer;
    if (obj == observer && !strcmp(f, "_firstIgnoreLimitedOpenCount")) *(int32_t *)out = *observer;
    if (!strcmp(f, "m_sendNavigationEvents")) *(uint8_t *)out = navigation;
    if (!strcmp((const char *)f, "m_RaycastResultCache")) { void *b = box; memcpy(out, &b, sizeof b); }
}
static void field_set_value(void *obj, void *f, void *value) {
    if (obj == observer && !strcmp(f, "_firstIgnoreLimitedOpenCount")) {
        *observer = *(int32_t *)value;
        ++sale_writes;
    } else ++unexpected;
}
static void *get_type(void *k) { return k; }
static void *object_get_class(void *obj) { (void)obj; return &looked[0]; }
static void *object_new(void *k) { (void)k; return box; }
static void *object_unbox(void *b) { return b == &yes ? &yes : zeros; }
static void *runtime_invoke(Method *m, void *obj, void **args, void **error) {
    const char *name = m->pointer;
    *error = NULL;
    if (!strcmp(name, "FindObjectsOfType")) {
        const char *kind = ((struct Kind *)args[0])->name;
        if ((opening && !strcmp(kind, "SplashScreen")) || (title && !strcmp(kind, "TitleScreen"))) return screen;
        if (!strcmp(kind, "RouletteRewardButtonAction")) return actions;
        return array;
    }
    if (!strcmp(name, "set_sendNavigationEvents")) { navigation = *(uint8_t *)args[0]; navigation_off += !navigation; }
    if (obj == &splash && !strcmp(name, "get_isActiveAndEnabled")) return &yes;
    if (obj == &splash && !strcmp(name, "GetComponent")) return &canvas;
    if (obj == &canvas && !strcmp(name, "set_enabled") && !*(uint8_t *)args[0]) ++hidden;
    if (obj == &splash && !strcmp(name, "OnTap")) ++taps;
    if (!strcmp(name, "get_Master") && !loaded) return NULL;
    if (!strcmp(name, "get_ActiveContext")) return &context;
    if (!strcmp(name, "get_EntityMTitleFlowMovieTable")) return &table;
    if (!strcmp(name, "get_EntityMDokanTable")) return &news_table;
    if (!strcmp(name, "get_StartDatetime")) return obj;
    if (!strcmp(name, "set_EndDatetime") && args[0] == obj) {
        if (obj == &daily) ++announcements;
        else if (obj == &introduction) ++introductions;
        else ++movies;
    }
    if (!strcmp(name, "get_gameObject")) {
        if (obj == &gift || obj == &mission) ++badge_queries;
        return obj;
    }
    if (!strcmp(name, "get_activeSelf")) return &yes;
    if (!strcmp(name, "SetActive") && !*(uint8_t *)args[0]) {
        if (obj == &gift || obj == &mission) ++counts;
        else if (obj == &roulette) ++buttons;
        else ++unexpected;
    }
    return box;
}
static uintptr_t zero(void) { return 0; }
static void *resolve(const char *name) {
    static const struct { const char *name; void *f; } table[] = {
        {"il2cpp_domain_get", (void *)domain_get}, {"il2cpp_domain_get_assemblies", (void *)domain_get_assemblies},
        {"il2cpp_assembly_get_image", (void *)assembly_get_image}, {"il2cpp_class_from_name", (void *)class_from_name},
        {"il2cpp_class_get_method_from_name", (void *)method_from_name}, {"il2cpp_class_get_field_from_name", (void *)field_from_name},
        {"il2cpp_field_get_value", (void *)field_get_value}, {"il2cpp_class_get_type", (void *)get_type},
        {"il2cpp_field_set_value", (void *)field_set_value},
        {"il2cpp_type_get_object", (void *)get_type}, {"il2cpp_object_get_class", (void *)object_get_class},
        {"il2cpp_object_new", (void *)object_new}, {"il2cpp_object_unbox", (void *)object_unbox},
        {"il2cpp_runtime_invoke", (void *)runtime_invoke}, {"il2cpp_array_length", (void *)length},
        {"il2cpp_array_object_header_size", (void *)zero}};
    for (size_t i = 0; i < sizeof table / sizeof *table; i++) if (!strcmp(name, table[i].name)) return table[i].f;
    return NULL;
}
// Ready, with the screen looked at once by a first press, so the next 250 ms of frames look only for what they act on.
static void start(void) {
    bunker_pad_prepare(resolve); bunker_pad_frame(NULL, 0);
    bunker_pad_request(PAD_BTN_X); bunker_pad_frame(NULL, 0);
}
int main(void) {
%s
return 0; }
"""


def run(body, harness=HARNESS):
    with tempfile.TemporaryDirectory() as tmp:
        main = Path(tmp) / "main.c"
        main.write_text(harness % body)
        exe = Path(tmp) / "frame"
        subprocess.run(  # noqa: S603  # fixed test command
            [  # noqa: S607  # PATH tool
                "cc",
                "-std=gnu11",
                "-Wall",
                "-Werror",
                "-Wno-unused-function",
                "-I",
                str(CPP),
                "-o",
                str(exe),
                str(main),
                str(CPP / "input/controller_actions.c"),
                str(CPP / "input/controller_rules.c"),
                "-lm",
            ],
            check=True,
        )
        return subprocess.run([str(exe)], check=True, capture_output=True, text=True, cwd=tmp).stdout.split()  # noqa: S603  # fixed test command


@pytest.mark.skipif(not shutil.which("cc"), reason="needs a C compiler")
class TestFrame:
    def test_work_for_each_frame_runs_whatever_the_controller_does(self):
        out = run(
            r"""
            bunker_pad_each_frame(count_frame);
            bunker_pad_prepare(resolve);
            bunker_pad_frame(NULL, 0); bunker_pad_frame(NULL, 1); bunker_pad_frame(NULL, 0);
            printf("%d", frames);""",
            HARNESS.replace("int main(void)", "static int frames;\nstatic void count_frame(void) { ++frames; }\nint main(void)"),
        )
        assert out == ["3"]

    def test_unitys_own_controller_and_key_navigation_is_off(self):
        # It presses what was last selected with A, Enter and Space, next to what Bunker presses. Off before the
        # first press, again for the next scene's event system, covered or not, and left alone while it is off.
        out = run(
            r"""
            static char system;
            bunker_pad_prepare(resolve);
            bunker_pad_frame(&system, 0);
            printf("%d%d ", navigation, navigation_off);
            bunker_pad_frame(&system, 0); bunker_pad_frame(&system, 1);
            printf("%d%d ", navigation, navigation_off);
            navigation = 1; bunker_pad_frame(&system, 1);
            printf("%d%d ", navigation, navigation_off);
            navigation = 1; bunker_pad_frame(NULL, 0);
            int at_once = navigation;
            usleep(260000); bunker_pad_frame(NULL, 0);
            printf("%d%d%d", at_once, navigation, navigation_off);""",
            WORLD,
        )
        assert out == ["01", "01", "02", "103"]

    def test_open_page_of_bunkers_own_takes_back_and_scrolling(self):
        # The story's log: the host sees a menu whose Back is the page's, and nothing of it reaches the game.
        out = run(
            r"""
            static const PadPage log = {count_frame, page_open_now, page_back, page_scroll};
            PadState state;
            bunker_pad_page(&log);
            bunker_pad_prepare(resolve);
            bunker_pad_request(PAD_BTN_B); bunker_pad_scroll(.5f, .5f, 0, .25f);
            bunker_pad_frame(NULL, 0); bunker_pad_state(&state);
            printf("%d%d%d ", state.screen == PAD_SCREEN_MENUS, state.popover, backs);
            opened = 1;
            bunker_pad_frame(NULL, 0); bunker_pad_state(&state);
            printf("%d%d%d ", state.screen == PAD_SCREEN_MENUS, state.popover, state.confirm);
            lookups = 0;
            bunker_pad_request(PAD_BTN_A); bunker_pad_request(PAD_BTN_B); bunker_pad_request(PAD_BTN_B | BUNKER_PAD_HOST_BACK);
            bunker_pad_scroll(.5f, .5f, 0, .25f);
            bunker_pad_frame(NULL, 0);
            printf("%d %.2f %u %d ", backs, scrolled, bunker_pad_host_backs(), lookups);
            bunker_pad_request(PAD_BTN_B);
            bunker_pad_frame(NULL, 1);
            printf("%d %d", backs, frames);""",
            HARNESS.replace(
                "int main(void)",
                "static int frames, opened, backs;\nstatic float scrolled;\nstatic void count_frame(void) { ++frames; }\n"
                "static int page_open_now(void) { return opened; }\nstatic void page_back(void) { ++backs; }\n"
                "static void page_scroll(float down) { scrolled += down; }\nint main(void)",
            ),
        )
        assert out == ["000", "110", "2", "0.25", "3", "0", "2", "4"]

    def test_watching_the_screen_never_searches_it_all_in_one_frame(self):
        # Each search walks every object in the scene, so a steady watch spreads them out.
        peak, total = map(
            int,
            run(
                r"""
            bunker_pad_prepare(resolve);
            int peak = 0, total = 0;
            for (int i = 0; i < 150; ++i) {
                PadState state;
                int before = lookups("Object");
                bunker_pad_state(&state);
                bunker_pad_frame(NULL, 0);
                usleep(8000);
                if (i < 40) continue;  // the first look takes everything at once
                int searched = lookups("Object") - before;
                total += searched;
                if (searched > peak) peak = searched;
            }
            printf("%d %d", peak, total);""",
                WORLD,
            ),
        )
        assert peak <= 2
        assert total > 6

    def test_what_a_search_found_is_remembered_for_a_second(self):
        # With the game's handles to keep what was found, a steady watch searches for each kind once a
        # second (four kinds here) where it searched four times a second.
        world = WORLD.replace(
            "static void *resolve(const char *name) {",
            """static void *held[64];
static uint32_t hold(void *obj, int pinned) { static uint32_t n; (void)pinned; held[++n & 63] = obj; return n & 63; }
static void *holding(uint32_t handle) { return held[handle]; }
static void release(uint32_t handle) { held[handle] = NULL; }
static void *resolve(const char *name) {
    if (!strcmp(name, "il2cpp_gchandle_new")) return (void *)hold;
    if (!strcmp(name, "il2cpp_gchandle_get_target")) return (void *)holding;
    if (!strcmp(name, "il2cpp_gchandle_free")) return (void *)release;""",
        )
        assert world != WORLD
        total, seconds = map(
            float,
            run(
                r"""
            bunker_pad_prepare(resolve);
            int total = 0;
            struct timespec from, to;
            for (int i = 0; i < 340; ++i) {
                PadState state;
                if (i == 40) clock_gettime(CLOCK_MONOTONIC, &from);  // the first look takes everything at once
                int before = lookups("Object");
                bunker_pad_state(&state);
                bunker_pad_frame(NULL, 0);
                usleep(8000);
                if (i >= 40) total += lookups("Object") - before;
            }
            clock_gettime(CLOCK_MONOTONIC, &to);
            printf("%d %f", total, (double)(to.tv_sec - from.tv_sec) + (double)(to.tv_nsec - from.tv_nsec) / 1e9);""",
                world.replace("#include <unistd.h>", "#include <unistd.h>\n#include <time.h>"),
            ),
        )
        assert seconds >= 2
        assert 0 < total <= 4 * (seconds + 1)

    def test_news_only_leaves_the_intro_movies_and_feature_introductions_alone(self):
        out = run(
            r"""
            FILE *f = fopen("skip_startup.conf", "w");
            fputs("skip_news=on\n", f); fclose(f);
            bunker_startup_load("skip_startup.conf");
            bunker_pad_prepare(resolve);
            opening = 1;
            printf("%d ", bunker_startup_frame());
            loaded = 1;
            usleep(120000);
            printf("%d ", bunker_startup_frame());
            bunker_startup_header(&header);
            printf("%d %d %d %d %d %d", announcements, introductions, movies, taps, counts, buttons);
        """,
            WORLD,
        )
        assert out == ["1", "0", "1", "0", "0", "0", "0", "0"]

    def test_interface_mods_target_only_the_selected_objects_even_after_refresh(self):
        out = run(
            r"""
            bunker_pad_prepare(resolve);
            const char *choices[] = {"hide_reward_counts=on\n", "hide_roulette=on\n",
                                     "hide_reward_counts=on\r\nhide_roulette=on\r\n", ""};
            for (int i = 0; i < 4; ++i) {
                FILE *f = fopen("skip_startup.conf", "w");
                fputs(choices[i], f); fclose(f);
                bunker_startup_load("skip_startup.conf");
                counts = buttons = 0;
                bunker_startup_header(&header);
                printf("%d %d %d ", counts, buttons, bunker_startup_frame());
                bunker_startup_header(&header);
                printf("%d ", counts);
            }
            printf("%d", unexpected);
        """,
            WORLD,
        )
        assert out == ["2", "0", "0", "4", "0", "1", "0", "0", "2", "1", "0", "4", "0", "0", "0", "0", "0"]

    def test_sale_notifications_follow_the_current_observer_without_silencing_missions(self):
        out = run(
            r"""
            bunker_pad_prepare(resolve);
            int32_t first = 0, second = 0;
            observer = &first;
            bunker_pad_frame(NULL, 1);
            printf("%d ", sale_writes);
            FILE *f = fopen("skip_startup.conf", "w");
            fputs("hide_sale_notifications=on\r\n", f); fclose(f);
            bunker_startup_load("skip_startup.conf");
            observer = NULL;
            bunker_pad_frame(NULL, 1);
            observer = &first;
            usleep(120000);
            bunker_pad_frame(NULL, 1);
            usleep(120000);
            bunker_pad_frame(NULL, 1);
            observer = &second;
            usleep(120000);
            bunker_pad_frame(NULL, 1);
            printf("%d %d %d %d", first == INT32_MAX, second == INT32_MAX, sale_writes, unexpected);
        """,
            WORLD,
        )
        assert out == ["0", "1", "1", "2", "0"]

    def test_destroyed_badges_stop_managed_calls_until_recreated(self):
        out = run(
            r"""
            bunker_pad_prepare(resolve);
            FILE *f = fopen("skip_startup.conf", "w");
            fputs("hide_reward_counts=on\n", f); fclose(f);
            bunker_startup_load("skip_startup.conf");
            bunker_startup_header(&header);
            printf("%d %d ", counts, badge_queries);
            badges_gone = 1;
            for (int i = 0; i < 120; ++i) bunker_startup_header(&header);
            printf("%d %d ", counts, badge_queries);
            badges_gone = 0;
            bunker_startup_header(&header);
            printf("%d %d", counts, badge_queries);
        """,
            WORLD,
        )
        assert out == ["2", "2", "2", "2", "4", "4"]

    def test_startup_off_does_no_lookups(self):
        out = run(r"""
            bunker_pad_prepare(resolve);
            bunker_startup_load("missing");
            bunker_pad_frame(NULL, 0);
            FILE *f = fopen("skip_startup.conf", "w");
            fputs("enabled=off\n", f); fclose(f);
            bunker_startup_load("skip_startup.conf");
            bunker_pad_frame(NULL, 0);
            printf("%d", lookups);
        """)
        assert out == ["0"]

    def test_startup_advances_only_the_splash_and_waits_for_the_login_movies(self):
        out = run(
            r"""
            FILE *f = fopen("skip_startup.conf", "w");
            fputs("enabled=on\r\n", f); fclose(f);
            bunker_startup_load("skip_startup.conf");
            bunker_pad_prepare(resolve);
            opening = 1;
            bunker_startup_frame();
            printf("%d %d %d ", hidden, taps, movies);
            opening = 0; title = 1;
            usleep(50000);
            printf("%d ", bunker_startup_frame());
            loaded = 1;
            usleep(120000);
            printf("%d ", bunker_startup_frame());
            bunker_pad_frame(NULL, 0);
            printf("%d %d %d", hidden, taps, movies);
        """,
            WORLD,
        )
        assert out == ["1", "1", "0", "1", "0", "1", "1", "2"]

    @pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux player's save layout")
    def test_linux_player_loads_startup_on_its_first_frame_without_a_controller(self):
        out = run(
            r"""
            mkdir("save", 0700);
            FILE *f = fopen("save/skip_startup.conf", "w");
            fputs("enabled=on\n", f); fclose(f);
            setenv("REINCOMP_PLAYER_DATA", ".", 1);
            bunker_pad_prepare(resolve);
            opening = loaded = 1;
            bunker_pad_frame(NULL, 0);
            printf("%d %d %d", hidden, taps, movies);
        """,
            WORLD,
        )
        assert out == ["1", "1", "2"]

    def test_a_frame_before_prepare_or_with_no_game_api_does_nothing(self):
        out = run(
            "bunker_pad_frame(NULL, 0); bunker_pad_prepare(missing); bunker_pad_frame(NULL, 0);"
            'bunker_pad_request(PAD_BTN_X); bunker_pad_frame(NULL, 0); printf("%d %d", lookups, domains);'
        )
        assert out == ["0", "0"]

    def test_the_first_frame_makes_presses_count_and_a_press_is_acted_on_once(self):
        # A press looks the game's classes up; with no press waiting a frame looks nothing up.
        out = run(
            "bunker_pad_prepare(resolve); bunker_pad_request(PAD_BTN_X); bunker_pad_frame(NULL, 0); int early = lookups;"
            "bunker_pad_request(PAD_BTN_X); bunker_pad_frame(NULL, 0); int first = lookups;"
            'bunker_pad_frame(NULL, 0); printf("%d %d %d", early, first > 0, lookups - first);'
        )
        assert out == ["0", "1", "0"]  # before the first frame a press is not taken, as on the phones

    def test_a_covered_frame_drops_what_is_waiting(self):
        out = run(
            "bunker_pad_prepare(resolve); bunker_pad_frame(NULL, 0);"
            "bunker_pad_request(PAD_BTN_X); bunker_pad_frame(NULL, 1); int covered = lookups;"
            'bunker_pad_frame(NULL, 0); printf("%d %d", covered, lookups);'
        )
        assert out == ["0", "0"]

    def test_a_covered_frame_does_not_watch_the_screen_either(self):
        out = run(
            "bunker_pad_prepare(resolve); bunker_pad_frame(NULL, 0); PadState s; bunker_pad_state(&s);"
            'bunker_pad_frame(NULL, 1); int covered = lookups; bunker_pad_frame(NULL, 0); printf("%d %d", covered, lookups > 0);'
        )
        assert out == ["0", "1"]  # asking for the state keeps the game side watching, but not under a cover

    def test_state_still_answers(self):
        out = run(
            "bunker_pad_prepare(resolve); bunker_pad_frame(NULL, 0); PadState s = {9, 9, 9, 9, 9}; bunker_pad_state(&s);"
            'printf("%d %d %d", s.screen, s.park, s.walking);'
        )
        assert out == [out[0], "0", "0"]
        assert out[0] in {"0", "1", "2"}


@pytest.mark.skipif(not shutil.which("cc"), reason="needs a C compiler")
class TestPresses:
    """Against a game whose classes exist but hold nothing: what each press looks up shows what it did."""

    def test_back_looks_for_the_back_key_handlers(self):
        out = run(
            'start(); int before = lookups("OutGameAndroidBackKey"); bunker_pad_request(PAD_BTN_B); bunker_pad_frame(NULL, 0);'
            'printf("%d %d", before, lookups("OutGameAndroidBackKey"));',
            WORLD,
        )
        assert out == ["0", "1"]

    def test_only_the_last_eight_of_more_waiting_presses_are_acted_on(self):
        out = run(
            "start(); for (int i = 0; i < 11; i++) bunker_pad_request(PAD_BTN_B); bunker_pad_frame(NULL, 0);"
            'printf("%d", lookups("OutGameAndroidBackKey"));',
            WORLD,
        )
        assert out == ["8"]

    def test_a_press_older_than_half_a_second_is_dropped(self):
        out = run(
            "start(); bunker_pad_request(PAD_BTN_B); usleep(600000); bunker_pad_frame(NULL, 0);"
            'int stale = lookups("OutGameAndroidBackKey"); bunker_pad_request(PAD_BTN_B); bunker_pad_frame(NULL, 0);'
            'printf("%d %d", stale, lookups("OutGameAndroidBackKey"));',
            WORLD,
        )
        assert out == ["0", "1"]

    def test_the_hosts_back_only_closes_the_pop_up_and_is_answered(self):
        # Windows' Escape: the game hears it as Back from the host, so here only the pop-up is looked for, never the
        # back-key handlers or the dialogs, and the host is told it was handled (no pop-up closed: the low bit is 0).
        out = run(
            'start(); int dialogs = lookups("DialogManager"), pops = lookups("PopoverAction"); unsigned before = bunker_pad_host_backs();'
            "bunker_pad_request(PAD_BTN_B | BUNKER_PAD_HOST_BACK); bunker_pad_frame(NULL, 0);"
            'printf("%u %u %d %d %d", before, bunker_pad_host_backs(), lookups("PopoverAction") - pops,'
            'lookups("OutGameAndroidBackKey"), lookups("DialogManager") - dialogs);',
            WORLD,
        )
        assert out == ["0", "2", "1", "0", "0"]

    def test_a_covered_frame_leaves_the_hosts_back_unanswered(self):
        out = run(
            "start(); bunker_pad_request(PAD_BTN_B | BUNKER_PAD_HOST_BACK); bunker_pad_frame(NULL, 1);"
            'printf("%u", bunker_pad_host_backs());',
            WORLD,
        )
        assert out == ["0"]

    def test_a_scroll_is_used_by_one_frame_and_finding_no_list_is_remembered(self):
        out = run(
            'start(); bunker_pad_scroll(.5f, .5f, 0, .3f); bunker_pad_frame(NULL, 0); int first = lookups("DarkScrollRect");'
            'bunker_pad_frame(NULL, 0); int idle = lookups("DarkScrollRect");'
            'bunker_pad_scroll(.5f, .5f, .2f, 0); bunker_pad_frame(NULL, 0); int held = lookups("DarkScrollRect");'
            "usleep(450000); bunker_pad_scroll(.5f, .5f, 0, .1f); bunker_pad_frame(NULL, 0);"
            'printf("%d %d %d %d", first, idle, held, lookups("DarkScrollRect"));',
            WORLD,
        )
        # Looked for once; a frame without scrolling looks for nothing; a sideways scroll within 400 ms does not look
        # again for the list that was not there; after 400 ms it is looked for again.
        assert out == ["1", "1", "1", "2"]

    def test_with_direct_buttons_off_a_controller_never_makes_the_screen_be_told_apart_but_a_key_does(self):
        out = run(
            "PadSettings off; pad_settings_defaults(&off); off.direct_buttons = 0; bunker_pad_settings(&off);"
            'start(); int pad = lookups("BattleSystemMenuPresenter");'
            "bunker_pad_request(PAD_BTN_RB | BUNKER_PAD_KEY); bunker_pad_frame(NULL, 0);"
            'printf("%d %d", pad, lookups("BattleSystemMenuPresenter"));',
            WORLD,
        )
        assert out == ["0", "1"]

    def test_next_target_goes_to_the_enemies(self):
        # In the field R3 means nothing; the target cycling itself needs a battle, which this game has not.
        out = run(
            'start(); bunker_pad_request(PAD_BTN_R3); bunker_pad_frame(NULL, 0); printf("%d", lookups("BattleEnemyStatusView"));', WORLD
        )
        assert out == ["0"]
