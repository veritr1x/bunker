// A stand-in for the game's IL2CPP API, for host tests of the modules that find everything by name (story_log.c,
// story_pause.c, story_hud.c). A test gives the field offsets in fields[] and answers calls in invoked(). One whose
// module looks through a class's methods defines FAKE_METHODS and gives them in signatures[], the same for every class.
// One whose module asks for an object's class defines FAKE_CLASS_OF and answers in class_of().
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct { const char *klass, *name; size_t offset; } FakeField;
typedef struct { void *pointer; const char *klass, *name; } FakeMethod;
#define AT(object, offset, type) (*(type *)((uint8_t *)(object) + (offset)))

extern FakeField fields[];
void *invoked(const char *klass, const char *name, void *object, void **args, void **exception);
void static_value(const char *name, void *value);

static void *fake_domain(void) { return (void *)"domain"; }
static void **fake_assemblies(void *domain, size_t *count) {
    static void *all[] = {(void *)"game"};
    (void)domain;
    *count = 1;
    return all;
}
static void *fake_image(void *assembly) { return assembly; }
static void *fake_class(void *image, const char *ns, const char *name) { (void)image; (void)ns; return (void *)name; }
static void *fake_method(void *klass, const char *name, int args) {
    FakeMethod *method = calloc(1, sizeof *method);
    (void)args;
    method->klass = klass;
    method->name = name;
    return method;
}
static void *fake_field(void *klass, const char *name) {
    for (FakeField *f = fields; f->name; f++)
        if (!strcmp(f->klass, klass) && !strcmp(f->name, name)) return f;
    return NULL;
}
static size_t fake_offset(void *field) { return ((FakeField *)field)->offset; }
static void fake_static(void *field, void *value) { static_value(((FakeField *)field)->name, value); }
static void fake_init(void *klass) { (void)klass; }
static void *fake_same(void *value) { return value; }
#ifndef FAKE_OBJECT
#define FAKE_OBJECT 64
#endif
static void *fake_new(void *klass) { (void)klass; return calloc(1, FAKE_OBJECT); }
static void *fake_array(void *klass, uintptr_t length) { (void)klass; return calloc(1, 32 + 8 * length); }
static void *fake_string(const char *text) { return (void *)text; }
static void *fake_invoke(FakeMethod *method, void *object, void **args, void **exception) {
    return invoked(method->klass, method->name, object, args, exception);
}
#ifdef FAKE_METHODS
typedef struct { const char *name; int args; const char *first; } FakeSignature;
extern FakeSignature signatures[];
typedef struct { FakeMethod method; FakeSignature *signature; } FakeListed;
static void *fake_methods(void *klass, void **iter) {
    FakeSignature *signature = *iter ? (FakeSignature *)*iter : signatures;
    if (!signature->name) return NULL;
    *iter = signature + 1;
    FakeListed *listed = calloc(1, sizeof *listed);
    *listed = (FakeListed){{listed, klass, signature->name}, signature};
    return listed;
}
static const char *fake_name(FakeListed *method) { return method->signature->name; }
static uint32_t fake_count(FakeListed *method) { return (uint32_t)method->signature->args; }
static void *fake_param(FakeListed *method, uint32_t index) { (void)index; return (void *)method->signature->first; }
static void fake_release(void *memory) { (void)memory; }
#endif
#ifdef FAKE_CLASS_OF
void *class_of(void *object);
#endif
static void *handles[256];
static uint32_t fake_handle(void *object, int pinned) {
    (void)pinned;
    for (uint32_t i = 1; i < sizeof handles / sizeof *handles; i++)
        if (!handles[i]) { handles[i] = object; return i; }
    return 0;
}
static void *fake_target(uint32_t handle) { return handles[handle]; }
static void fake_free(uint32_t handle) { handles[handle] = NULL; }

static void *resolve(const char *name) {
    static const struct { const char *name; void *function; } all[] = {
        {"domain_get", (void *)fake_domain}, {"domain_get_assemblies", (void *)fake_assemblies}, {"assembly_get_image", (void *)fake_image},
        {"class_from_name", (void *)fake_class}, {"class_get_method_from_name", (void *)fake_method},
        {"class_get_field_from_name", (void *)fake_field}, {"field_get_offset", (void *)fake_offset},
        {"field_static_get_value", (void *)fake_static}, {"runtime_class_init", (void *)fake_init}, {"class_get_type", (void *)fake_same},
        {"type_get_object", (void *)fake_same}, {"object_new", (void *)fake_new}, {"string_new", (void *)fake_string},
        {"runtime_invoke", (void *)fake_invoke}, {"gchandle_new", (void *)fake_handle}, {"gchandle_get_target", (void *)fake_target},
#ifdef FAKE_METHODS
        {"class_get_methods", (void *)fake_methods}, {"method_get_name", (void *)fake_name}, {"method_get_param_count", (void *)fake_count},
        {"method_get_param", (void *)fake_param}, {"type_get_name", (void *)fake_same}, {"free", (void *)fake_release},
#endif
#ifdef FAKE_CLASS_OF
        {"object_get_class", (void *)class_of},
#endif
        {"array_new", (void *)fake_array}, {"gchandle_free", (void *)fake_free}};
    for (size_t i = 0; i < sizeof all / sizeof *all; i++)
        if (!strcmp(name + strlen("il2cpp_"), all[i].name)) return all[i].function;
    return NULL;
}
static void said(const char *message) { fprintf(stderr, "%s\n", message); }
