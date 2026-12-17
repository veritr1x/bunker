#pragma once
#include "chapter.h"
namespace reincomp::field {
struct CanvasView {
    P ui=nullptr,tmp=nullptr,face=nullptr;
    P root=nullptr,canvas=nullptr,rect=nullptr;
    P textMethod=nullptr,colorMethod=nullptr,rawColor=nullptr,raycast=nullptr;
    struct Element {
        P go=nullptr,t=nullptr,graphic=nullptr;
        std::string message;
        bool shown=true;
        void show(bool on) {if (shown!=on) {visible(go,on);shown=on;}}
        void move(float x,float y) {
            V2 p{x,y};
            FIELD_ENGINE("RectTransform::set_anchoredPosition_Injected",void(*)(P,V2*))(t,&p);
        }
        void dims(float w,float h) {
            V2 d{w,h};
            FIELD_ENGINE("RectTransform::set_sizeDelta_Injected",void(*)(P,V2*))(t,&d);
        }
        void say(const char *s) {
            if (s && message!=s) {
                static P write=unity.method(klass("TMP_Text","TMPro"),"set_text",1);
                unity.call(write,graphic,{unity.string_new(s)});
                message=s;
            }
        }
    };
    struct Slot {
        Element element;
        P opacity=nullptr;
        Widget previous;
    };
    std::vector<Slot> elements;
    float scale=0;
    Element box(World &w,P owner,float x,float y,float width,float height,
                Color c={},const char *border=nullptr,float fontSize=0,int align=0x202) {
        Element e;
        e.go=w.node(fontSize?"Message":"Border",owner);
        e.t=w.keep(add(e.go,klass("RectTransform")));
        e.dims(width,height);e.move(x,y);
#ifdef REINCOMP_HANDHELD_SCENE
        if(border && !fontSize)
            e.graphic=rawImage(w,e.go,loadImage(w,file(border),true));
        else
#endif
        e.graphic=w.keep(add(e.go,fontSize?tmp:ui));
        unity.set(raycast,e.graphic,false);
        if(fontSize) {
            unity.call(unity.method(textMethod,"set_font",1),e.graphic,{face});
            unity.set(unity.method(textMethod,"set_fontSize",1),e.graphic,fontSize);
            unity.set(unity.method(textMethod,"set_alignment",1),e.graphic,align);
            unity.set(unity.method(textMethod,"set_enableWordWrapping",1),e.graphic,false);
            unity.set(unity.method(textMethod,"set_characterSpacing",1),e.graphic,fontSize>22?.86f:2.f);
            unity.set(colorMethod,e.graphic,c);
        } else {
#ifndef REINCOMP_HANDHELD_SCENE
            if(border) {
                auto sprite=picture(w,loadImage(w,file(border),true));
                unity.call(unity.method(ui,"set_sprite",1),e.graphic,{sprite});
            }
#endif
            unity.set(rawColor,e.graphic,c);
        }
        return e;
    }
    void makeCanvas(World &w,int order) {
        const std::string path="/containers/headupdisplay/event_message_player/tower_radio_message/"
                               "event_message_base_root/event_message_base";
        ui=klass("Image","UnityEngine.UI");tmp=klass("TextMeshProUGUI","TMPro");
        textMethod=klass("TMP_Text","TMPro");
        auto graphic=klass("Graphic","UnityEngine.UI");
        colorMethod=unity.method(textMethod,"set_color",1);
        rawColor=unity.method(graphic,"set_color",1);
        raycast=unity.method(graphic,"set_raycastTarget",1);
        auto ref=find((path+"/event_message_text").c_str());
        if(ref)face=unity.call(unity.method(textMethod,"get_font"),component(ref,tmp));
        if(!face)for(auto item:instances(tmp)){
            face=unity.call(unity.method(textMethod,"get_font"),item);if(face)break;
        }
        if(!face)throw std::runtime_error("radio typeface");
        w.keep(face);
        root=w.node("External field canvas");
        visible(root,false);
        canvas=w.keep(add(root,klass("Canvas")));rect=w.keep(tr(root));
        FIELD_ENGINE("Canvas::set_renderMode",void(*)(P,int))(canvas,0);
        FIELD_ENGINE("Canvas::set_sortingOrder",void(*)(P,int))(canvas,order);
    }
    void open(World &w,const Output &o,bool battle) {
        if(!o.widgetCount)return;
        makeCanvas(w,battle?3:201);
        for(unsigned i=0;i<o.widgetCount;i++) {
            const auto &spec=o.widgets[i];
            P owner=spec.parent<0?rect:elements.at(spec.parent).element.t;
            auto e=box(w,owner,spec.x,spec.y,spec.width,spec.height,spec.color,
                       spec.image.bytes[0]?spec.image.bytes:nullptr,spec.fontSize,spec.alignment);
            elements.push_back({e,nullptr,spec});
        }
        visible(root,true);
        verify(!unity.failed,"External field HUD unavailable");
    }
    void apply(World &world,const Output &o) {
        verify(o.widgetCount==elements.size());
        if(elements.empty())return;
        if(scale!=o.scale) {
            scale=o.scale;
            FIELD_ENGINE("Canvas::set_scaleFactor",void(*)(P,float))(canvas,scale);
        }
        for(unsigned i=0;i<o.widgetCount;i++) {
            auto &slot=elements[i];auto &e=slot.element;
            auto &before=slot.previous;
            auto &next=o.widgets[i];
            verify(next.parent==before.parent && next.fontSize==before.fontSize &&
                   next.image.is(before.image.bytes) && next.alignment==before.alignment);
            if(before.x!=next.x||before.y!=next.y)e.move(next.x,next.y);
            if(before.width!=next.width||before.height!=next.height)e.dims(next.width,next.height);
            if(std::memcmp(&before.color,&next.color,sizeof(Color)))
                unity.set(next.fontSize?colorMethod:rawColor,e.graphic,next.color);
            if(next.fontSize)e.say(next.text.bytes);
            if(!slot.opacity && next.opacity!=1)
                slot.opacity=world.keep(add(e.go,klass("CanvasGroup")));
            if(slot.opacity && (before.opacity!=next.opacity || next.opacity!=1))
                FIELD_ENGINE("CanvasGroup::set_alpha",void(*)(P,float))(slot.opacity,next.opacity);
            e.show(next.shown);
            before=next;
        }
    }
};
} // namespace reincomp::field
