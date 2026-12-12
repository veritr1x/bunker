// Runtime bindings for the shared battle controls. Resolve by managed name on
// each host. No engine objects are owned here. Always call on Unity's thread.
#pragma once

#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <initializer_list>

namespace bunker::battle {
using Object = void *;
using Resolve = void *(*)(const char *);
using Log = void (*)(const char *);

struct Unity {
    Object (*domain_get)();
    Object *(*domain_get_assemblies)(Object, size_t *);
    Object (*assembly_get_image)(Object);
    Object (*class_from_name)(Object, const char *, const char *);
    Object (*class_get_method_from_name)(Object, const char *, int);
    Object (*class_get_field_from_name)(Object, const char *);
    size_t (*field_get_offset)(Object);
    Object (*class_get_type)(Object);
    Object (*type_get_object)(Object);
    Object (*object_new)(Object);
    Object (*object_get_class)(Object);
    Object (*object_unbox)(Object);
    Object (*string_new)(const char *);
    Object (*runtime_invoke)(Object, Object, Object *, Object *);
    const char *(*method_get_name)(Object);
    uint32_t (*gchandle_new)(Object, int);
    void (*gchandle_free)(uint32_t);
    Object (*gchandle_get_target)(uint32_t);
    Log report = nullptr;
    bool failed = false;

    bool init(Resolve resolve, Log log) {
        report = log;
#define BATTLE_API(name) if (!(name = reinterpret_cast<decltype(name)>(resolve("il2cpp_" #name)))) { \
    error("missing API", #name); return false; }
        BATTLE_API(domain_get)
        BATTLE_API(domain_get_assemblies)
        BATTLE_API(assembly_get_image)
        BATTLE_API(class_from_name)
        BATTLE_API(class_get_method_from_name)
        BATTLE_API(class_get_field_from_name)
        BATTLE_API(field_get_offset)
        BATTLE_API(class_get_type)
        BATTLE_API(type_get_object)
        BATTLE_API(object_new)
        BATTLE_API(object_get_class)
        BATTLE_API(object_unbox)
        BATTLE_API(string_new)
        BATTLE_API(runtime_invoke)
        BATTLE_API(method_get_name)
        BATTLE_API(gchandle_new)
        BATTLE_API(gchandle_free)
        BATTLE_API(gchandle_get_target)
#undef BATTLE_API
        return true;
    }

    void error(const char *what, const char *name) {
        if (!failed && report) {
            char line[256];
            std::snprintf(line, sizeof line, "Real-time battles: %s %s", what, name ? name : "");
            report(line);
        }
        failed = true;
    }

    Object klass(const char *ns, const char *name) {
        size_t n = 0;
        auto assemblies = domain_get_assemblies(domain_get(), &n);
        for (size_t i=0; i<n; ++i) {
            if (auto k = class_from_name(assembly_get_image(assemblies[i]),ns,name)) return k;
        }
        error("missing class", name);
        return nullptr;
    }
    Object type(Object k) { return k ? type_get_object(class_get_type(k)) : nullptr; }

    Object method(Object k, const char *name, int arity=0) {
        Object m = k ? class_get_method_from_name(k,name,arity) : nullptr;
        if (!m) error("missing method", name);
        return m;
    }
    size_t offset(Object k, const char *name) {
        auto f = k ? class_get_field_from_name(k,name) : nullptr;
        if (!f) error("missing field", name);
        return f ? field_get_offset(f) : 0;
    }

    Object call(Object m, Object self=nullptr, std::initializer_list<Object> params={}) {
        if (!m || failed) return nullptr;
        Object ex = nullptr;
        auto value = runtime_invoke(m,self,params.size() ? const_cast<Object *>(params.begin()) : nullptr,&ex);
        if (ex) error("game refused",method_get_name(m));
        return ex ? nullptr : value;
    }
    template<class T> T value(Object box) {
        T data{};
        if (box) std::memcpy(&data,object_unbox(box),sizeof data);
        return data;
    }
    template<class T> void set(Object m, Object self, T v) { call(m,self,{&v}); }
    template<class T> static T read(Object obj, size_t at) {
        T v{};
        if (obj) std::memcpy(&v,static_cast<uint8_t *>(obj)+at,sizeof v);
        return v;
    }
};
} // namespace bunker::battle
