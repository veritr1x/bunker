#pragma once

#include "real_time_unity.h"
#include <algorithm>
#include <array>
#include <cmath>

namespace bunker::battle {
// Small, antialiased bitmaps for the battle canvas. They are generated once
// per layout, never fetched from a bundle or rebuilt on a combat frame.
struct Inlay {
    enum Motif { Strip, Button, Label, Cue, Me, Lock, Portrait, Action, Count };
    struct Pixel { uint8_t r,g,b,a; };
    static constexpr Pixel empty{0,0,0,0}, black{13,12,11,208}, gold{194,178,139,238},
                           edge{144,130,101,185}, white{243,234,203,255}, shadow{25,22,18,242};

    static Pixel pixel(Motif shape,float x,float y,float w,float h) {
        float a=std::abs(x), b=std::abs(y);
        float dx=w*.5f-a, dy=h*.5f-b;
        if (shape==Portrait) {
            const float d=61-a-b;
            if (a+std::abs(y-66)<5.5f) return shadow;
            if (a+std::abs(y-66)<7.5f) return white;
            if (d< -4.5f || d>6) return empty;
            if (d< -3.25f || (d>4 && d<5.3f)) return edge;
            if (d>=-1.8f && d<1.6f) return white;
            if (d>=-2.9f && d<3.2f) return shadow;
            return empty;
        }
        if (shape==Lock) {
            const float r=a+b;
            // Leave an aperture around the game's own lock-on symbol.
            if (r>23 || r<15 || (a>6.5f && b>6.5f)) return empty;
            if (r>=17.5f && r<20.5f) return white;
            return r>16 && r<22 ? shadow : empty;
        }
        if (shape==Me) {
            float r=a+b;
            if (r>10) return empty;
            if (r>8 || r<2.2f) return shadow;
            return white;
        }
        if (shape==Action) {
            const float d=(dx-b)*.707107f;
            if (d<0) return empty;
            if (d<1.1f) return shadow;
            if (d<2.5f) return gold;
            if (d<5.5f) return black;
            if (d<6.4f) return edge;
            if (a+std::abs(b-h*.34f)<3.5f) return gold;
            return Pixel{25,22,18,203};
        }
        if (shape==Button) {
            // Wide keys have a short flat top. Single keys are diamonds.
            float d=std::min(dy,(dx-b)*.707107f);
            if (d<0) return empty;
            if (d<1) return gold;
            if (d<2.6f) return black;
            if (d<3.2f) return edge;
            return Pixel{46,42,35,175};
        }
        if (shape==Label || shape==Cue) {
            const bool cue=shape==Cue;
            float d=std::min(dy,(dx-.7f*b)*.82f);
            if (d<0) return empty;
            if (d<.8f) return cue ? gold : edge;
            if (dx<7 && dx>.7f*b+1.5f) return cue ? edge : gold;
            return cue ? white : black;
        }
        // Chamfered ends and inset rules echo the native menu, Auto and
        // speed controls. Keep the centre translucent over the scenery.
        const float d=std::min(dy,(dx-b*.63f)*.846f);
        if (d<0) return empty;
        if (d<1.f) return edge;
        if (d<2.7f) return shadow;
        if (d<3.5f && (dx<32 || dy<4)) return gold;
        if (std::abs(dx-10)+b<2.5f) return white;
        if (std::abs(dx-10)+b<4) return shadow;
        if (std::abs(dx-10)+b<5.2f) return gold;
        if (dy<6.5f && dx<53 && dy>5.4f) return edge;
        return Pixel{18,16,14,uint8_t(204+18*b/(.5f*h))};
    }

    struct Tile { Motif shape{}; int w=0,h=0; uint32_t handle=0; };
    std::array<Tile,16> cache{};
    Object kRaw{}, kTexture{}, kPixel{}, create{}, setPixels{}, apply{}, setTexture{};
    Object (*array)(Object,uintptr_t){};
    void init(Unity &u,Resolve api) {
        array=reinterpret_cast<decltype(array)>(api("il2cpp_array_new"));
        if (!array) { u.error("missing API","array_new"); return; }
        kRaw=u.klass("UnityEngine.UI","RawImage");
        kTexture=u.klass("UnityEngine","Texture2D");
        kPixel=u.klass("UnityEngine","Color32");
        create=u.method(kTexture,".ctor",4);
        setPixels=u.method(kTexture,"SetPixels32",1);
        apply=u.method(kTexture,"Apply",2);
        setTexture=u.method(kRaw,"set_texture",1);
    }
    Object texture(Unity &u,Motif shape,int w,int h) {
        for (auto &tile:cache) {
            if (tile.handle) {
                if (tile.shape==shape && tile.w==w && tile.h==h)
                    return u.gchandle_get_target(tile.handle);
                continue;
            }
            int width=w*2,height=h*2,rgba=4;
            bool mipmaps=false,discard=true;
            auto object=u.object_new(kTexture);
            if (!object) break;
            u.call(create,object,{&width,&height,&rgba,&mipmaps});
            if (u.failed) return nullptr;
            tile={shape,w,h,u.gchandle_new(object,0)};
            auto pixels=array(kPixel,uintptr_t(width)*height);
            if (!pixels || !tile.handle) break;
            auto *data=reinterpret_cast<Pixel *>(static_cast<uint8_t *>(pixels)+32);
            for (int row=0; row<height; ++row)
                for (int col=0; col<width; ++col)
                    data[row*width+col]=pixel(shape,(col+.5f-width*.5f)*.5f,(row+.5f-height*.5f)*.5f,float(w),float(h));
            u.call(setPixels,object,{pixels});
            u.call(apply,object,{&mipmaps,&discard});
            return object;
        }
        u.error("cannot draw","battle controls");
        return nullptr;
    }
    void release(Unity &u,Object destroy) {
        for (auto &tile:cache) if (tile.handle) {
            Object obj=u.gchandle_get_target(tile.handle);
            if (Unity::read<Object>(obj,16)) {
                Object exception=nullptr;
                u.runtime_invoke(destroy,nullptr,&obj,&exception);
            }
            u.gchandle_free(tile.handle);
            tile={};
        }
    }
};
} // namespace bunker::battle
