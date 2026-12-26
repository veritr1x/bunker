#pragma once
#include "unity.h"

namespace reincomp::field {
// One selected chapter or scene owns the archive at a time. All resource
// types are checked before passing data to Unity.
inline Archive assets;
inline Block file(const std::string &key) {return assets.get(key,Image);}
inline P managed(Block b) {
    static P byte=klass("Byte","System");
    return array(byte,b.n,b.p,b.n);
}
inline P loadImage(World &w,Block src,bool clamp=false) {
    static P tex=klass("Texture2D");
    P image=w.resource(unity.object_new(tex));
    if (!FIELD_ENGINE("Texture2D::Internal_CreateImpl",uint8_t(*)(P,int,int,int,int,int,P))(
            image,2,2,-1,4,1,nullptr) ||
        !FIELD_ENGINE("ImageConversion::LoadImage",uint8_t(*)(P,P,uint8_t))(image,managed(src),1))
        throw std::runtime_error("field texture");
    FIELD_ENGINE("Texture::set_wrapMode",void(*)(P,int))(image,clamp?1:0);
    FIELD_ENGINE("Texture::set_filterMode",void(*)(P,int))(image,2);
    FIELD_ENGINE("Texture::set_anisoLevel",void(*)(P,int))(image,4);
    return image;
}
inline P opaque() {
    // UnloadUnusedAssets can clear the Unity object between the two
    // halves of the quest even when the managed wrapper is still pinned.
    static uint32_t handle=0;
    if(handle) {
        auto cached=unity.gchandle_get_target(handle);
        if(alive(cached))return cached;
        unity.gchandle_free(handle);
        handle=0;
    }
    handle=[]{
#if defined(__ANDROID__)
        constexpr auto material="material/android";
#elif defined(__APPLE__)
        constexpr auto material="material/ios";
#elif defined(_WIN32)
        constexpr auto material="material/windows";
#else
        constexpr auto material="material/linux";
#endif
#ifdef REINCOMP_HANDHELD_SCENE
        // Only the asynchronous memory loader is retained on phones. Reading
        // assetBundle completes this small local shader request before use.
        auto request=FIELD_ENGINE("AssetBundle::LoadFromMemoryAsync_Internal",P(*)(P,uint32_t))(managed(assets.get(material,Material)),0);
        auto bundle=request?FIELD_ENGINE("AssetBundleCreateRequest::get_assetBundle",P(*)(P))(request):nullptr;
#else
        auto bundle=FIELD_ENGINE("AssetBundle::LoadFromMemory_Internal",P(*)(P,uint32_t))(managed(assets.get(material,Material)),0);
#endif
        if (!bundle) throw std::runtime_error("field material bundle");
        auto effect=FIELD_ENGINE("AssetBundle::LoadAsset_Internal",P(*)(P,P,P))(bundle,
            unity.string_new("assets/field/opaque.shader"),unity.type(klass("Shader")));
        if (!alive(effect)) {
            FIELD_ENGINE("AssetBundle::Unload",void(*)(P,uint8_t))(bundle,1);
            throw std::runtime_error("field shader");
        }
        auto pin=unity.gchandle_new(effect,0);
        FIELD_ENGINE("AssetBundle::Unload",void(*)(P,uint8_t))(bundle,0);
        return pin;
    }();
    return unity.gchandle_get_target(handle);
}
struct Projection {
    P scan=nullptr;
    std::vector<P> surfaces;
    void apply(const Actor &actor) {
        if(!scan)return;
        static int mainTex=prop("_MainTex");
        V2 uv=actor.scroll;
        FIELD_ENGINE("Material::SetTextureOffsetImpl_Injected",void(*)(P,int,V2*))(scan,mainTex,&uv);
        for(auto m:surfaces)tint(m,actor.tint);
        tint(scan,actor.signal);
    }
};
struct Library {
    // The projection is one translucent silhouette. Resolve its front
    // surface after the glass behind it, then tint it and add the scan.
    enum class Pass : int { Solid=2000, Glass=3000, EchoDepth=3001, Echo=3002, Scan=3003 };
    World &world;
    unsigned vertices=0,surfaces=0;
    std::string stripe;
    std::map<std::string,P> images;
    std::map<std::tuple<std::string,Pass,bool>,P> materials;
    explicit Library(World &w):world(w){}
    P image(const std::string &key) {
        P &t=images[key];
        if(!t)t=loadImage(world,file(key));
        return t;
    }
    P paint(const std::string &key,Pass pass=Pass::Solid,bool clip=false) {
        P &m=materials[{key,pass,clip}];
        if (m) return m;
#ifdef REINCOMP_HANDHELD_SCENE
        // The handheld player omits Hidden/Internal-Colored. The existing solid
        // pass with a white default texture gives the same vertex colours.
        if(key.empty())return m=world.material(opaque());
#else
        if (key.empty()) return m=world.solid();
#endif
        bool writeDepth=pass==Pass::Solid || pass==Pass::EchoDepth;
        m=world.material(writeDepth?opaque():shader("UI/Default"),{},int(pass));
        if(pass==Pass::EchoDepth)value(m,"_ColorMask",0);
        static int id=prop("_MainTex");
        FIELD_ENGINE("Material::SetTextureImpl",void(*)(P,int,P))(m,id,image(key));
        if(clip) {
            FIELD_ENGINE("Material::EnableKeyword",void(*)(P,P))(m,unity.string_new("UNITY_UI_ALPHACLIP"));
            value(m,"_UseUIAlphaClip",1);
        }
        return m;
    }
    Mesh part(Block &b,P parent,Skeleton bones=nullptr,P bind=nullptr,Projection *ghost=nullptr,
              float emphasis=1,unsigned jointCount=0) {
        auto name=b.text(),tex=b.text(63,true);
        unsigned n=b.number(65535,1),count=b.number(786432,3);
        auto flags=b.number(31);
        const bool weighted=flags&Weighted;
        verify(count%3==0 && weighted==bool(bones) && (!weighted || jointCount));
        vertices+=n;
        verify(vertices<=1000000 && ++surfaces<=1024);
        Geometry g;
        b.read(g.vertices,n); b.read(g.colors,n); b.read(g.uv,n); b.read(g.faces,count);
        for(auto index:g.faces)verify(unsigned(index)<n);
        for(auto v:g.vertices)verify(point(v));
        for(auto v:g.uv)verify(std::abs(v.x)<1e5f && std::abs(v.y)<1e5f);
        for(auto &c:g.colors){verify(rgba(c));if(flags&Emissive)c.a*=emphasis;}
        Influences influences;
        if (weighted) {
            auto src=b.take(8*n);
            influences.counts.resize(n);
            for(size_t j=0;j<n;++j) for(int k=0;k<4;k++) {
                int weight=src.p[j*8+k];
                if (!weight) continue;
                verify(src.p[j*8+4+k]<jointCount);
                influences.counts[j]++;
                influences.bones.push_back({weight/255.f,src.p[j*8+4+k]});
            }
        }
        bool glass=flags&Glass,clip=flags&Cutout;
        auto m=paint(tex,ghost?Pass::Echo:glass?Pass::Glass:Pass::Solid,clip);
        auto result=world.build(name.c_str(),g,m,parent,bones,bind,weighted?&influences:nullptr);
        if(ghost) {
            // Use two draws of the same skinned submesh. The first writes
            // only depth, with the same hair cutouts as the pilot. All parts
            // finish that pass before any skin, eyes or clothing can blend.
            static P material=klass("Material");
            P passes[]={paint(tex,Pass::EchoDepth,clip),m};
            FIELD_ENGINE("Renderer::SetMaterialArray",void(*)(P,P))(
                result.renderer,array(material,2,passes,sizeof passes));
            auto &surfaces=ghost->surfaces;
            if(std::find(surfaces.begin(),surfaces.end(),m)==surfaces.end())surfaces.push_back(m);
            if(!ghost->scan)ghost->scan=paint(stripe,Pass::Scan);
            if(flags&Scan) {
                for(size_t j=0;j<n;++j) {
                    auto &v=g.vertices[j];
                    g.uv[j]={.5f,(v.y+.1f)*.5f};
                    g.colors[j]={};
                    v.x*=1.004f;v.z*=1.004f;
                }
                world.build("Signal",g,ghost->scan,parent,bones,bind,&influences);
            }
        }
        return result;
    }
};
} // namespace reincomp::field
