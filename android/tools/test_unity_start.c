#include "unity_start.h"
#include <assert.h>
#include <pthread.h>
#include <stdint.h>
#include <string.h>
#include <stdatomic.h>
#include <sched.h>

static int image, calls, messages, success;
static void *published;
static void *(*probe)(void);

static void *(*find_class)(void *, const char *, const char *);
static atomic_int reading, queries;

static void *lookup(void *assembly, const char *ns, const char *name) {
    assert(assembly == &image && !strcmp(ns, "UnityEngine") && !strcmp(name, "Light"));
    assert(!atomic_exchange(&reading, 1));
    sched_yield();
    ++queries;
    atomic_store(&reading, 0);
    return assembly;
}

static void *lookups(void *unused) {
    (void)unused;
    for (int i = 0; i < 50; ++i) assert(find_class(&image, "UnityEngine", "Light") == &image);
    return NULL;
}

static void *corlib(void) { return published; }
static void report(const char *line) {
    assert(!strcmp(line, "Unity runtime initialized"));
    assert(probe() == &image);
    ++messages;
}

static void *worker(void *unused) {
    (void)unused;
    assert(corlib() == &image);
    assert(!probe());
    return NULL;
}

static int slow_start(void) {
    ++calls;
    published = &image;  // the real player does this partway through init
    pthread_t handle;
    assert(!pthread_create(&handle, NULL, worker, NULL));
    assert(!pthread_join(handle, NULL));
    return success;
}

static int init(const char *name) {
    assert(!strcmp(name, "game"));
    return slow_start();
}

static int init_wide(const uint16_t *name) {
    assert(name[0] == 0x6708 && !name[1]);
    return slow_start();
}

int main(void) {
    assert(unity_start_symbol("il2cpp_get_corlib", corlib) == (void *)corlib);
    unity_start_watch(init, init_wide, corlib, lookup, report);
    assert(!unity_start_symbol("il2cpp_init", NULL));
    assert(unity_start_symbol(NULL, init) == (void *)init);
    assert(unity_start_symbol("other", init) == (void *)init);
    assert(unity_start_symbol("il2cpp_init", init_wide) == (void *)init_wide);
    probe = unity_start_symbol("il2cpp_get_corlib", corlib);
    int (*start)(const char *) = unity_start_symbol("il2cpp_init", init);
    int (*start_wide)(const uint16_t *) = unity_start_symbol("il2cpp_init_utf16", init_wide);
    assert(!probe());
    assert(!start("game") && !probe() && messages == 0);
    success = 1;
    assert(start("game") && probe() == &image && messages == 1);
    const uint16_t domain[] = {0x6708, 0};
    assert(start_wide(domain) && probe() == &image && messages == 2);
    assert(calls == 3);
    find_class = unity_start_symbol("il2cpp_class_from_name", lookup);
    assert(find_class != NULL && find_class != lookup);
    assert(unity_start_symbol("il2cpp_class_from_name", init) == (void *)init);
    pthread_t threads[6];
    for (int i = 0; i < 6; ++i) assert(!pthread_create(&threads[i], NULL, lookups, NULL));
    for (int i = 0; i < 6; ++i) assert(!pthread_join(threads[i], NULL));
    assert(queries == 300);
    return 0;
}
