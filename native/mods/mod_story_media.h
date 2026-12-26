#pragma once
#include "mod_story_data.h"
#include "../real_time/real_time_view.h"
#include <map>

namespace reincomp::stories {
using bunker::battle::View;
using bunker::battle::Object;
using bunker::battle::Unity;
using bunker::battle::Colour;
using Piece=View::Piece;

// Keep managed references alive between frames; release native Unity resources as well.
struct Handle {
    uint32_t id=0;
    Object get(Unity &u) const { return id ? u.gchandle_get_target(id) : nullptr; }
    void reset(Unity &u,Object next=nullptr) {
        if (id) u.gchandle_free(id);
        id=next ? u.gchandle_new(next,0) : 0;
    }
    void destroy(View &v) {
        if (auto obj=get(v.u)) v.u.call(v.destroy,nullptr,{obj});
        reset(v.u);
    }
};
struct Texture {
    Handle object;
    int w=1,h=1;
    bool used=false;
};
struct Media {
    std::map<string,Texture> textures;
    Path dir;
    string playing;
    Handle request,clip;
    Object source=nullptr, done=nullptr;

    Texture &load(View &v,const string &name) {
        auto &tex=textures[name];
        if (tex.used || tex.object.id) { tex.used=true; return tex; }
        tex.used=true;
        decode(v,name,tex,false);
        return tex;
    }
    // A model uses Unity's PNG decoder once and keeps only the CPU pixels
    // while its level is visible. Ordinary story art stays GPU-only.
    template<class Image>
    void bitmap(View &v,const string &name,Image &result,size_t available) {
        Texture tex;
        decode(v,name,tex,true,available);
        auto u=v.u;
        auto obj=tex.object.get(u);
        if (!obj) return;
        auto get=u.class_get_method_from_name(v.inlay.kTexture,"GetPixels32",1);
        int lod=0;
        auto array=get?u.call(get,obj,{&lod}):u.call(u.method(v.inlay.kTexture,"GetPixels32"),obj);
        size_t size=size_t(tex.w)*tex.h;
        if (array && size<=available && Unity::read<size_t>(array,24)==size) {
            result.width=tex.w;
            result.height=tex.h;
            result.pixels.resize(size);
            std::memcpy(result.pixels.data(),static_cast<unsigned char *>(array)+32,4*size);
        }
        tex.object.destroy(v);
    }
    void decode(View &v,const string &name,Texture &tex,bool readable,size_t available=0) {
        auto data=bytes(dir/name,readable?8*1024*1024:64*1024*1024);
        if (data.empty()) return;
        if (readable) {
            if (data.size()<24 || std::memcmp(data.data(),"\x89PNG\r\n\x1a\n\0\0\0\rIHDR",16)) return;
            auto dimension=[&](int from) {
                unsigned n=0;
                for (int i=0;i<4;++i) n=256*n+uint8_t(data[from+i]);
                return n;
            };
            unsigned w=dimension(16),h=dimension(20);
            if (!w || !h || w>1024 || h>1024 || w*h>available) return;
        }
        Unity u=v.u;
        auto buf=v.inlay.array(u.klass("System","Byte"),data.size());
        if (!buf || u.failed) return;
        std::memcpy(static_cast<uint8_t *>(buf)+32,data.data(),data.size());
        auto obj=u.object_new(v.inlay.kTexture);
        int w=2,h=2,rgba=4;
        bool mip=false,discard=!readable;
        if (!obj) return;
        u.call(v.inlay.create,obj,{&w,&h,&rgba,&mip});
        auto read=u.method(u.klass("UnityEngine","ImageConversion"),"LoadImage",3);
        if (!u.value<bool>(u.call(read,nullptr,{obj,buf,&discard}))) {
            v.u.call(v.destroy,nullptr,{obj});
            if (v.u.report) v.u.report("External story: unable to decode image");
            return;
        }
        auto type=u.klass("UnityEngine","Texture");
        tex.w=std::max(1,u.value<int>(u.call(u.method(type,"get_width"),obj)));
        tex.h=std::max(1,u.value<int>(u.call(u.method(type,"get_height"),obj)));
        tex.object.reset(u,obj);
    }
    void collect(View &v,bool all=false) {
        for (auto it=textures.begin();it!=textures.end();) {
            if (all || !it->second.used) {
                it->second.object.destroy(v);
                it=textures.erase(it);
            } else { it->second.used=false; ++it; }
        }
    }
    void dispose(Unity &u,bool cancel) {
        if (auto r=request.get(u)) {
            auto cls=u.object_get_class(r);
            if (cancel) u.call(u.method(cls,"Abort"),r);
            u.call(u.method(cls,"Dispose"),r);
            request.reset(u);
        }
    }
    void music(View &v,const string &name) {
        if (playing==name) return;
        Unity u=v.u;
        dispose(u,true);
        if (source && Unity::read<Object>(source,16)) u.call(u.method(u.object_get_class(source),"set_clip",1),source,{nullptr});
        clip.destroy(v);
        playing=name;
        if (name.empty()) { source=nullptr; return; }
        string path=(dir/name).generic_u8string();
        string url=path.front()=='/' ? "file://" : "file:///";
        for (unsigned char c:path) {
            if ((c>='a' && c<='z') || (c>='A' && c<='Z') || (c>='0' && c<='9') ||
                std::strchr("/_.-:",c)) url+=char(c);
            else { char code[4]; std::snprintf(code,4,"%%%02X",c); url+=code; }
        }
        int type=name.substr(64)==".ogg" ? 14 : name.substr(64)==".wav" ? 20 : 13;
        auto create=u.method(u.klass("UnityEngine.Networking","UnityWebRequestMultimedia"),"GetAudioClip",2);
        auto r=u.call(create,nullptr,{u.string_new(url.c_str()),&type});
        if (!r) return;
        request.reset(u,r);
        auto cls=u.object_get_class(r);
        done=u.method(cls,"get_isDone");
        u.call(u.method(cls,"SendWebRequest"),r);
        if (u.failed) dispose(v.u,true);
    }
    void poll(View &v) {
        Unity u=v.u;
        auto r=request.get(u);
        if (!r || !u.value<bool>(u.call(done,r))) return;
        if (!u.value<bool>(u.call(u.method(u.object_get_class(r),"get_isNetworkError"),r))) {
            auto handler=u.klass("UnityEngine.Networking","DownloadHandlerAudioClip");
            auto result=u.call(u.method(handler,"GetContent",1),nullptr,{r});
            if (result) {
                clip.reset(u,result);
                auto audio=u.klass("UnityEngine","AudioSource");
                if (!source) source=u.call(v.add,v.v.root,{u.type(audio)});
                if (source) {
                    u.call(u.method(audio,"set_clip",1),source,{result});
                    u.set(u.method(audio,"set_volume",1),source,.38f);
                    u.set(u.method(audio,"set_loop",1),source,true);
                    u.call(u.method(audio,"Play"),source);
                }
            }
        }
        dispose(v.u,false);
    }
};
} // namespace reincomp::stories
