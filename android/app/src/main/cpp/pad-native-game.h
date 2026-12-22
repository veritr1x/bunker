#pragma once
// The game side of the native controller (desktop-skip.h, desktop-move.h, desktop-focus.h) for the players
// that reach IL2CPP through a resolver rather than linked exports: Linux (linuxBunkerResolve) and the phones
// (the resolver Bunker's modules get). Call these on Unity's main thread only, after start(resolve).
// The Windows player compiles the same headers in native-frame-log.h.
#include "pad-native.h"
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <initializer_list>
#include <iterator>
#include <string>
#include <string_view>
#include <vector>
#include <sys/stat.h>

#define PAD_EXPORT static
namespace pad_native_game {
using P=void *;
using ULONGLONG=uint64_t;
using Resolve=void *(*)(const char *);
inline Resolve resolveApi=nullptr;
inline ULONGLONG GetTickCount64() {
    timespec now{};
    clock_gettime(CLOCK_MONOTONIC,&now);
    return ULONGLONG(now.tv_sec)*1000+ULONGLONG(now.tv_nsec)/1000000;
}
// The IL2CPP functions by name, looked up once each.
inline void *api(const char *name) {
    struct Entry { const char *name; void *fn; };
    static Entry cache[64];
    static int used=0;
    for (int i=0;i<used;++i) if (cache[i].name==name || !std::strcmp(cache[i].name,name)) return cache[i].fn;
    void *fn=resolveApi ? resolveApi(name) : nullptr;
    if (used<64) cache[used++]={name,fn};
    return fn;
}
template<class... A> uintptr_t invoke(const char *name,A... args) {
    auto fn=reinterpret_cast<uintptr_t (*)(A...)>(api(name));
    return fn ? fn(args...) : 0;
}
// Unity's internal calls, as the Windows player's registry gives them.
struct Registry {
    P at(const char *name) const {
        static auto icall=reinterpret_cast<P (*)(const char *)>(api("il2cpp_resolve_icall"));
        return icall ? icall(name) : nullptr;
    }
} inline registry;
inline P il2cpp_domain_get() { return P(invoke("il2cpp_domain_get")); }
inline P il2cpp_domain_get_assemblies(P domain,size_t *count) { return P(invoke("il2cpp_domain_get_assemblies",domain,count)); }
inline P il2cpp_assembly_get_image(P assembly) { return P(invoke("il2cpp_assembly_get_image",assembly)); }
inline P il2cpp_class_from_name(P image,const char *ns,const char *name) { return P(invoke("il2cpp_class_from_name",image,ns,name)); }
inline P il2cpp_class_get_method_from_name(P cls,const char *name,int count) {
    return P(invoke("il2cpp_class_get_method_from_name",cls,name,count));
}
inline P il2cpp_class_get_field_from_name(P cls,const char *name) { return P(invoke("il2cpp_class_get_field_from_name",cls,name)); }
inline P il2cpp_class_get_type(P cls) { return P(invoke("il2cpp_class_get_type",cls)); }
inline P il2cpp_type_get_object(P type) { return P(invoke("il2cpp_type_get_object",type)); }
inline const char *il2cpp_class_get_name(P cls) { return reinterpret_cast<const char *>(invoke("il2cpp_class_get_name",cls)); }
inline bool il2cpp_class_is_subclass_of(P cls,P parent,bool interfaces) {
    return (invoke("il2cpp_class_is_subclass_of",cls,parent,interfaces)&0xff)!=0;
}
inline uint32_t il2cpp_array_object_header_size() { return uint32_t(invoke("il2cpp_array_object_header_size")); }

// Resolver builds also run in the Windows test harness, without the desktop player.
#define PAD_RESOLVER_BUILD
#include "desktop-skip.h"
#include "desktop-move.h"
#include "desktop-focus.h"
#undef PAD_RESOLVER_BUILD

inline void start(Resolve resolve) { if (!resolveApi) resolveApi=resolve; }
inline const pad_native::Game &game() {
    static const pad_native::Game g=[]{
        pad_native::Game out;
        out.focus=DesktopPadFocus;
        out.move=desktop_move::DesktopPadMove;
        out.moving=[]{ return desktop_move::DesktopPadMoving()!=0; };
        return out;
    }();
    return g;
}
// Unity's Application.runInBackground while the controller plays behind other windows (background_gamepad=on);
// off again gives the game its own value back. Without it the player stops or slows its frames there.
inline void runInBackground(bool want) {
    using namespace desktop_skip;
    static P application=type("UnityEngine","Application");
    static int original=-1;
    if (!application) return;
    if (original<0) {
        P box=nullptr;
        bool on=false;
        original=call(application,nullptr,"get_runInBackground",{},&box) && value(box,on) && on ? 1 : 0;
    }
    bool on=want || original==1;
    call(application,nullptr,"set_runInBackground",{&on});
}
// controller.conf as Pod Programs writes it: native_movement=on gives the stick to the game's own pan listener.
inline void configure(std::string_view text) {
    std::string_view value;
    for (std::string_view rest=text; !rest.empty();) {
        const auto end=rest.find_first_of("\r\n");
        const auto line=rest.substr(0,end);
        if (line.substr(0,16)=="native_movement=") value=line.substr(16);
        if (end==rest.npos) break;
        rest.remove_prefix(end+1);
    }
    desktop_move::configure(value=="on");
}
// Reads the whole file again whenever it changes (a pointer image is one line of tens of kilobytes).
inline void configureFrom(const char *path) {
    static std::string seen;
    static time_t seenAt=0;
    static off_t seenSize=-1;
    struct stat info{};
    if (!path || ::stat(path,&info)!=0) {
        if (seenSize>=0) { seenSize=-1; configure({}); }
        return;
    }
    if (seen==path && info.st_mtime==seenAt && info.st_size==seenSize) return;
    seen=path; seenAt=info.st_mtime; seenSize=info.st_size;
    std::string text;
    if (FILE *file=std::fopen(path,"rb")) {
        char buffer[16384];
        for (size_t got; (got=std::fread(buffer,1,sizeof buffer,file))>0;) text.append(buffer,got);
        std::fclose(file);
    }
    configure(text);
}
}  // namespace pad_native_game
#undef PAD_EXPORT
