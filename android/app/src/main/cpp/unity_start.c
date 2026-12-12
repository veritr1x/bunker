#include "unity_start.h"
#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <string.h>

// While Unity is creating the domain, il2cpp_domain_get can create it
// on a second thread. Neither a non-null core library nor an assembly count
// that has stopped changing proves that il2cpp_init has returned.
static int (*initialize)(const char *);
static int (*initialize_utf16)(const uint16_t *);
static void *(*core_library)(void);
static void *(*lookup_class)(void *, const char *, const char *);
static pthread_mutex_t lookup_lock = PTHREAD_MUTEX_INITIALIZER;
static void (*log_line)(const char *);
static atomic_int starting;

void unity_start_watch(void *init, void *init_utf16, void *corlib, void *find_class,
                       void (*report)(const char *)) {
    initialize = init;
    initialize_utf16 = init_utf16;
    core_library = corlib;
    lookup_class = find_class;
    log_line = report;
}

static int finish(int result) {
    // If initialization failed, keep the existing worker timeouts. Never
    // attach a worker to the partially constructed domain.
    if (result) {
        atomic_store(&starting, 0);
        if (log_line) log_line("Unity runtime initialized");
    }
    return result;
}

static int start(const char *name) {
    atomic_store(&starting, 1);
    return finish(initialize(name));
}

static int start_utf16(const uint16_t *name) {
    atomic_store(&starting, 1);
    return finish(initialize_utf16(name));
}

static void *ready_library(void) {
    if (atomic_load(&starting)) return NULL;
    void *image = core_library();
    return atomic_load(&starting) ? NULL : image;
}

// Unity builds each image's name table on first use. Multiple Bunker
// workers can reach the same image at once and see only part of the table.
// Serialize their queries, leaving the game's own calls untouched.
static void *find_class(void *image, const char *ns, const char *name) {
    pthread_mutex_lock(&lookup_lock);
    void *klass = lookup_class(image, ns, name);
    pthread_mutex_unlock(&lookup_lock);
    return klass;
}

void *unity_start_symbol(const char *name, void *function) {
    // Only observe the validated game's own exports. Unity still calls its
    // normal initializer. Only Bunker asks for the guarded core library.
    if (!name || !function) return function;
    if (function == (void *)initialize && !strcmp(name, "il2cpp_init")) return (void *)start;
    if (function == (void *)initialize_utf16 && !strcmp(name, "il2cpp_init_utf16")) return (void *)start_utf16;
    if (function == (void *)core_library && !strcmp(name, "il2cpp_get_corlib")) return (void *)ready_library;
    if (function == (void *)lookup_class && !strcmp(name, "il2cpp_class_from_name")) return (void *)find_class;
    return function;
}
