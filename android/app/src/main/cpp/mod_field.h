#pragma once
#include "mod_geometry.h"
#include "mod_story_media.h"
#include <array>

namespace reincomp::stories {
// Keep the menu's camera and lighting intact while the chapter is running.
struct Field {
    Handle target,colors;
    std::vector<Surface> room,unit;
    Projector projection;
    string name,actor;
    static constexpr int width=960,height=540;
    int pixelWidth=width,pixelHeight=height;
    float previousX=-1,previousCamera=-1,previousPhase=-1;
    int previousFacing=0;
    void clear(View &v) {
        colors.reset(v.u);
        target.destroy(v);
        *this={};
    }
    void init(View &v,const Path &dir,const Walk &w) {
        room=loadField(dir/w.deck,false);
        if (actor!=w.actor) unit=loadField(dir/w.actor,true);
        actor=w.actor; name=w.deck;
        previousFacing=0;
        allocate(v);
    }
    void allocate(View &v,bool compact=false) {
        auto &u=v.u;
        int x=compact?640:width,y=compact?360:height,format=4;
        if (target.id && pixelWidth!=x) {
            colors.reset(u);
            target.destroy(v);
        }
        if (target.id) return;
        pixelWidth=x; pixelHeight=y;
        auto texture=u.object_new(v.inlay.kTexture);
        if (!texture) throw std::runtime_error("Cannot create field texture");
        target.reset(u,texture);
        bool mip=false;
        u.call(v.inlay.create,texture,{&x,&y,&format,&mip});
        auto data=v.inlay.array(v.inlay.kPixel,x*y);
        if (!data || u.failed) throw std::runtime_error("Cannot allocate field colors");
        colors.reset(u,data);
    }
    uint32_t *buffer(View &v) {
        auto array=colors.get(v.u);
        if (!target.get(v.u) || !array) throw std::runtime_error("Missing field texture");
        return reinterpret_cast<uint32_t *>(static_cast<uint8_t *>(array)+32);
    }
    void upload(View &v) {
        auto &u=v.u;
        auto texture=target.get(u),array=colors.get(u);
        u.call(v.inlay.setPixels,texture,{array});
        bool mip=false,discard=false;
        u.call(v.inlay.apply,texture,{&mip,&discard});
    }
    // The canvas samples RGBA32 as sRGB in the linear player. The software
    // renderer emits display intensities, so compensate once before upload.
    static void displayColors(uint32_t *pixels,int count,bool grayscale=false) {
        static const auto srgb=[] {
            std::array<uint32_t,256> lut{};
            for (int i=0;i<256;++i) {
                float l=i/255.f;
                float value=l<=.0031308f ? 12.92f*l : 1.055f*std::pow(l,1/2.4f)-.055f;
                lut[i]=uint32_t(value*255+.5f);
            }
            return lut;
        }();
        for (int i=0;i<count;++i) {
            auto c=pixels[i];
            auto red=srgb[c&255];
            pixels[i]=grayscale?0xff000000|red*0x010101u:
                0xff000000|red|(srgb[(c>>8)&255]<<8)|(srgb[(c>>16)&255]<<16);
        }
    }
    void frame(View &v,float x,float follow,int facing,float distance,bool moving) {
        float phase=moving?distance/10.f:-1.f;
        if (x==previousX && std::abs(follow-previousCamera)<.04f &&
            facing==previousFacing && phase==previousPhase) return;
        auto pixels=buffer(v);
        projection.render(pixels,width,height,room,unit,x*.01f,follow*.01f,facing,phase);
        displayColors(pixels,width*height,true);
        upload(v);
        previousX=x; previousCamera=follow; previousFacing=facing; previousPhase=phase;
    }
};
} // namespace reincomp::stories
