#pragma once
#include "mod_level_renderer.h"
#include "mod_field.h"

namespace reincomp::stories {
// A book is immutable during play. Keep transient controls, checkpoint data
// and the renderer out of the shared UI's original dialogue/field code.
struct Workshop {
    std::vector<Progress> saves;
    std::vector<float> timers;
    std::vector<int> commands;
    Exploration level;
    LevelRenderer painter;
    int area=-1,confirmation=-1,focus=-1;
    float sinceSave=0,frameAge=0;
    bool preview=false;

    void open(const Book &book,const Path &folder) {
        *this={};
        for (auto &c:book.campaigns) saves.emplace_back().open(c,folder);
    }
    Progress *get(const Book &book,int scene) {
        if (scene<0 || book.scenes[scene].campaign<0) return nullptr;
        return &saves.at(book.scenes[scene].campaign);
    }
    const Screen *screen(const Book &book,int scene) {
        auto *p=get(book,scene);
        return p?&p->spec->screen(scene):nullptr;
    }
    bool spatial(const Book &book,int scene) {
        auto *s=screen(book,scene);
        return s && s->level;
    }
    void arrive(Progress &p,int scene,int world,bool resume) {
        p.arrive(scene,world,resume);
        focus=-1;
        timers.clear();
        for (auto &timer:p.spec->screen(scene).timers) timers.push_back(float(timer.ms));
    }
    void setup(Progress &p,int index,bool menu=false) {
        if (area==index && preview==menu) return;
        area=index;
        preview=menu;
        auto place=p.places.find(index);
        level.start(p.spec->screen(index).level,p,place==p.places.end()?nullptr:&place->second);
        level.camera(p,0,true);
        frameAge=1;
    }
    void paint(Field &field,View &view,const Progress &p) {
        auto pixels=field.buffer(view);
        painter.render(pixels,field.pixelWidth,field.pixelHeight,level,p);
        Field::displayColors(pixels,field.pixelWidth*field.pixelHeight);
        field.upload(view);
        field.previousFacing=0;
        frameAge=0;
    }

    static Colour rgba(uint32_t c) {
        // The game presents the story canvas in linear color space. A
        // creator's #RRGGBB should match the same swatch on a model.
        float alpha=float(c>>24)/255;
        Field::displayColors(&c,1);
        return {float(c&255)/255,float((c>>8)&255)/255,float((c>>16)&255)/255,alpha};
    }
    static bool visible(const Widget &w,const Progress &p) {
        return p.allows(w.when) && (w.action<0 || p.enabled(w.action));
    }
    static int nextButton(const Screen &s,const Progress &p,int from,int direction) {
        int n=int(s.widgets.size());
        if (from<0 && direction<0) from=0;
        for (int i=0;i<n;++i) {
            from=(from+n+direction)%n;
            auto &w=s.widgets[from];
            if (w.kind==Widget::Button && visible(w,p)) return from;
        }
        return -1;
    }
    // Dedicated screens start on their first button. Over a walking or
    // dialogue scene, X / Tab explicitly gives the controls focus.
    bool navigate(const Screen &s,const Progress &p,const Input &keys) {
        int before=focus;
        if (keys.click && !s.custom) focus=-1;
        else if (keys.openEntry || (keys.bindings&1)) {
            focus=focus>=0 && !s.custom?-1:nextButton(s,p,focus,1);
        } else if ((s.custom || focus>=0) && (keys.up || keys.down)) {
            focus=nextButton(s,p,focus,keys.down?1:-1);
        }
        return before!=focus;
    }
    static int button(const Screen &s,const Progress &p,const Input &keys,float x,float y) {
        for (auto &w:s.widgets) if (w.action>=0 &&
            ((keys.click && w.hit(x,y)) || (w.bind && (keys.bindings&(1<<w.bind)))) && visible(w,p)) return w.action;
        return -1;
    }

    template<class UI>
    void widgets(UI &ui,const Progress &p,const Screen &s) {
        if (focus>=0 && !visible(s.widgets.at(focus),p)) focus=-1;
        if (focus<0 && s.custom && !ui.touch()) focus=nextButton(s,p,-1,1);
        for (auto &w:s.widgets) {
            if (!visible(w,p)) continue;
            float x=float(w.x),y=float(w.y),width=float(w.width),h=float(w.height);
            auto color=rgba(w.color);
            if (w.background>>24) ui.rect(x,y,width,h,rgba(w.background));
            if (focus>=0 && &w==&s.widgets[focus]) {
                ui.rect(x,y,width,h,ui.paper);
                color=ui.ink;
            }
            if (w.kind==Widget::Panel) ui.rect(x,y,width,h,color);
            else if (w.kind==Widget::Image) {
                auto image=ui.image(w.image,x+width*.5f,y+h*.5f,width,h);
                ui.v.paint(image,color);
            } else if (w.kind==Widget::Meter) {
                float ratio=std::clamp(float(p.values[w.value])/w.limit,0.f,1.f);
                if (ratio>0) ui.rect(x,y,width*ratio,h,color);
            } else {
                auto caption=p.expand(w.text);
                if (w.bind && !ui.touch() && !ui.usingPad) caption=std::to_string(w.bind)+"    "+caption;
                int margin=w.kind==Widget::Button?10:0;
                ui.label(x+margin,y,width-2*margin,h,caption,w.size,color,3+w.align);
            }
        }
    }
    Change tick(const Screen &s,Progress &p,float dt) {
        Change changes;
        for (size_t i=0;i<s.timers.size();++i) {
            if (timers[i]<0 || (timers[i]-=dt*1000)>0) continue;
            auto &t=s.timers[i];
            timers[i]=t.repeat?std::max(0.f,timers[i]+t.ms):-1;
            changes.merge(p.apply(t.action));
            if (changes.target>=0 || changes.suspend || changes.finish) break;
        }
        return changes;
    }
    template<class UI>
    void background(UI &ui,int index,bool menu) {
        Progress &p=*get(ui.book,index);
        Progress replay;
        if (menu && p.complete) {
            replay.spec=p.spec;
            replay.reset();
        }
        auto &current=replay.spec?replay:p;
        setup(current,index,menu);
        ui.field.name.clear(); // Reinitialize legacy fields on a format change.
        ui.field.allocate(ui.v,ui.touch());
        ui.displayField();
        painter.prepare(*current.spec,*level.level,[&](auto &name,auto &image,size_t available) {
            ui.media.bitmap(ui.v,name,image,available);
        });
        paint(ui.field,ui.v,current);
        if (menu || ui.scene!=index) return;
        ui.nearStop=-1;
        ui.prompt=ui.rect(0,0,300,52,ui.shade);
        ui.promptText=ui.label(0,0,280,51,"",19,ui.paper,4);
        ui.v.show(ui.prompt,false); ui.v.show(ui.promptText,false);
        ui.backing=ui.rect(40,622,740,64,ui.shade);
        ui.hint=ui.label(60,628,700,24,p.expand(ui.book.scenes[index].text),18,ui.paper);
        ui.controls=ui.label(60,654,700,22,ui.touch()?"Drag to move  /  Tap the floor to walk  /  Tap a prompt to interact"
            :ui.usingPad?"Stick    Move           A    Interact           X    Controls           B    Back"
            :"W A S D    Move       Shift    Walk       Enter    Interact       Tab    Controls       Esc    Back",15,ui.mist);
    }
    template<class UI>
    Change explore(UI &ui,float x,float y,float dt) {
        auto &p=*get(ui.book,area);
        if (area!=ui.scene) return {};
        commands.clear();
        level.step(p,ui.keys,dt,commands);
        Change result;
        for (int action:commands) {
            result.merge(p.apply(action));
            if (result.target>=0 || result.finish || result.suspend) return result;
        }
        if (result.fired) return result;
        frameAge+=dt;
        // Movement and control handling run at game speed. Bound the rate
        // of large texture uploads on high-refresh displays.
        if (frameAge>=(ui.touch()?.032f:.015f)) paint(ui.field,ui.v,p);
        ui.hintTime-=dt;
        ui.v.show(ui.backing,ui.hintTime>0);
        ui.v.show(ui.hint,ui.hintTime>0);
        ui.v.show(ui.controls,ui.hintTime>0);
        int nearest=level.nearest;
        if (ui.nearStop!=nearest) {
            ui.nearStop=nearest;
            ui.v.show(ui.prompt,nearest>=0);
            ui.v.show(ui.promptText,nearest>=0);
            if (nearest>=0) {
                auto caption=(ui.touch()?"":ui.usingPad?"A     /     ":"Enter     /     ")+p.expand(level.level->triggers[nearest].label);
                ui.v.u.call(ui.v.text,ui.promptText.graphic,{ui.v.u.string_new(caption.c_str())});
            }
        }
        if (nearest>=0) {
            auto &t=level.level->triggers[nearest];
            // Keep the target in view and the prompt still under a finger
            // as the camera finishes easing into place.
            float cx=640,cy=564;
            auto &s=p.spec->screen(area);
            for (auto &w:s.widgets) if (visible(w,p) && w.x<cx+150 && w.x+w.width>cx-150 &&
                                         w.y<cy+26 && w.y+w.height>cy-26) cy=132;
            ui.v.move(ui.prompt,cx-640,360-cy);
            ui.v.move(ui.promptText,cx-640,360-cy);
            if (ui.keys.choose || (ui.keys.click && std::abs(x-cx)<=150 && std::abs(y-cy)<=26))
                return p.apply(t.action);
        }
        if (ui.keys.click) level.goTo(x,y);
        return {};
    }
};
} // namespace reincomp::stories
