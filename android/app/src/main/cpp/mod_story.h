#pragma once
#include "mod_story_entry.h"
#include "mod_picturebook.h"
#include "mod_workshop.h"
#include <cstdlib>

namespace reincomp::stories {
struct Player {
    using Resolve=bunker::battle::Resolve;
    using Log=bunker::battle::Log;
    static constexpr Colour ink{.14f,.14f,.13f,1},paper{.89f,.88f,.83f,1};
    static constexpr Colour shade{.105f,.107f,.102f,.94f},mist{.88f,.87f,.82f,.65f};
    View v{};
    Media media;
    Field field;
    IllustratedWalk picture;
    Workshop workshop;
    std::map<int,float> locations;
    float hintTime=0;
    Book book;
    Input keys{};
    bool opened=false,dirty=false,paused=false,usingPad=false,direct=false;
    int scene=-1,world=-1,cursor=0,page=0;
    float prevX=0,prevY=0,scale=1,originalSpeed=1;
    float playerX=0,camera=0,travel=0,destination=-1;
    int facing=1,nearStop=-1;
    Object parent=nullptr,setUV=nullptr,speed=nullptr,bestFit=nullptr,minSize=nullptr,maxSize=nullptr,rich=nullptr;
    Piece sky,deck,spar,actor,shadow,prompt,promptText;
    struct Row { Piece body,label; int index; float x,y,w,h; };
    std::vector<Row> rows;
    std::vector<string> pages;
    std::map<int,std::vector<bool>> visited;
    StoryEntry entry;
    QuestReturn returning;

    // Handhelds pass their private Pod Programs directory when playing locally.
    Path touchRoot,touchSave;
    bool touch() const { return !touchRoot.empty(); }
    Path directory() const {
        if (touch()) return touchRoot;
#ifdef _WIN32
        auto root=_wgetenv(L"REINCOMP_PLAYER_DATA");
#else
        auto root=std::getenv("REINCOMP_PLAYER_DATA");
#endif
        return root && *root?Path(root)/"pods":Path{};
    }
    bool input(const Input &next) {
        static const bool enabled=std::getenv("REINCOMP_LOCAL_STORIES")!=nullptr;
        if (!enabled && !touch()) return false;
        keys=next;
        if (next.gamepad!=usingPad && (next.gamepad || next.choose || next.back || next.click ||
                                      next.left || next.right || next.up || next.down || next.bindings)) {
            usingPad=next.gamepad;
            dirty=true;
        }
        if (opened) return true;
        if (!entry.selected(keys)) return false;
        returning={};
        return openBook(entry.selectedChapter,nullptr,entry.subquests?-1:entry.selectedSlot);
    }
    bool openBook(int chapter,const QuestReturn *handoff=nullptr,int slot=-1) {
        try {
            auto dir=directory();
            if (dir.empty()) return false;
            auto data=bytes(dir/"external-scenes.bin",16*1024*1024);
            if (data.empty()) return false;
            book=Reader{data}.decode();
            if (!book.filter(entry.subquests,chapter) || !book.menuSlot(slot)) return false;
#ifdef _WIN32
            auto saves=dir.parent_path()/"server";
#else
            auto saves=dir.parent_path()/"save";
#endif
            workshop.open(book,touch()?touchSave:saves);
            int resume=-1;
            if (handoff) {
                for (auto &link:book.menu) {
                    auto *p=workshop.get(book,link.target);
                    if (p && handoff->matches(*p,link.target)) { resume=link.target; break; }
                }
                if (resume<0) { workshop={}; book={}; return false; }
            }
            media.dir=dir/"external-files";
            opened=true;
            direct=book.menu.size()==1 && book.menu.front().direct;
            enter(-1);
            if (resume>=0) start(resume);
            else if (direct) start(book.menu.front().target);
            keys.click=keys.choose=keys.back=keys.up=keys.down=keys.openEntry=false;
            keys.bindings=0;
            return true;
        } catch (const std::exception &) {
            std::fprintf(stderr,"External stories: cannot load story index\n");
            opened=false;
            return false;
        }
    }
    void returnToQuest() {
        if (!returning.quest) return;
        if (!entry.owner.id) { returning.left=true; returning.visible=0; return; }
        if (!returning.left || !entry.subquests || keys.inactive) return;
        if (keys.click || keys.back || keys.openEntry) { returning={}; return; }
        auto &item=returning.chapter?entry.card.hit:entry.button;
        if (!item.id || (returning.chapter && entry.card.chapter!=returning.chapter)) return;
        if ((returning.visible+=std::clamp(keys.dt,.001f,.1f))<.45f) return;
        returning.visible=.2f;
        Input probe{};
        probe.openEntry=true;
        // Wait until the native result, transition and any reward dialog
        // are gone. Confirm, Start and Done always remain player actions.
        if (!entry.hit(probe,item)) return;
        auto handoff=std::move(returning);
        returning={};
        openBook(handoff.chapter,&handoff);
    }
    static std::vector<string> paginate(const string &s) {
        std::vector<string> result;
        size_t start=0;
        do {
            size_t end=start,last=start;
            int line=0,width=0;
            while (end<s.size() && line<5) {
                unsigned char c=s[end];
                if (c=='\n') { ++line; width=0; }
                else if (c<128 || c>=192) width+=c<128 ? 1 : 2;
                if (c==' ' || c=='\n') last=end+1;
                if (width>=49) { ++line; width=0; }
                ++end;
                while (end<s.size() && (s[end]&0xc0)==0x80) ++end;
            }
            if (end<s.size() && last>start+(end-start)/2) end=last;
            result.push_back(s.substr(start,end-start));
            start=end;
        } while (start<s.size());
        return result;
    }
    void remember(bool persist=true) {
        auto *p=workshop.get(book,scene);
        if (!p || p->current<0) return;
        p->page=page;
        if (world>=0) {
            if (workshop.area==world && !workshop.preview) {
                p->places[world]=workshop.level.checkpoint();
            } else if (book.scenes[world].walk.width) {
                uint64_t mask=0;
                auto &stops=visited[world];
                for (size_t i=0;i<stops.size();++i) if (stops[i]) mask|=uint64_t(1)<<i;
                p->places[world]={{playerX,0},0,mask};
            }
        }
        if (persist) {
            bool warning=p->unsaved;
            p->save();
            workshop.sinceSave=0;
            if (warning!=p->unsaved) dirty=true;
        }
    }
    bool illustrated() const { return world>=0 && book.scenes[world].walk.illustrated(); }
    void enter(int next,bool resume=false) {
        remember(next<0);
        scene=next;
        dirty=true; cursor=page=0; destination=-1;
        workshop.confirmation=-1;
        if (scene<0) {
            workshop.focus=-1;
            world=workshop.area=-1;
            visited.clear(); locations.clear();
            return;
        }
        auto &s=book.scenes[scene];
        auto *progress=workshop.get(book,scene);
        int previous=world;
        if (resume && progress) {
            world=progress->world;
            if (world>=0 && !book.scenes[world].walk.width && !workshop.spatial(book,world)) world=-1;
        }
        if (workshop.spatial(book,scene) || s.walk.width) world=scene;
        else if (!s.image.empty() || (progress && progress->spec->screen(scene).custom)) world=-1;
        if (world>=0 && book.scenes[world].walk.width && (previous!=world || resume)) {
            if (previous>=0 && book.scenes[previous].walk.width) locations[previous]=playerX;
            auto &w=book.scenes[world].walk;
            playerX=locations.count(world)?locations[world]:float(w.spawn);
            visited[world].resize(w.stops.size());
            if (progress && progress->places.count(world)) {
                auto &place=progress->places[world];
                playerX=std::clamp(place.at.x,float(w.left),float(w.right));
                for (size_t i=0;i<w.stops.size();++i) visited[world][i]=bool(place.visited&(uint64_t(1)<<i));
            }
            hintTime=w.guide?6.f:0.f;
            camera=std::clamp(playerX,640.f,w.width-640.f);
            travel=0; facing=playerX>w.width*.85f?-1:1;
        }
        if (progress) {
            workshop.arrive(*progress,scene,world,resume);
            if (workshop.spatial(book,world)) {
                workshop.setup(*progress,world);
                if (world!=previous) hintTime=6;
            } else workshop.area=-1;
        }
        if (illustrated()) picture.enter(scene!=world);
        auto script=progress?progress->expand(s.text):s.text;
        pages=illustrated()?Novel::paginate(script):paginate(script);
        if (progress && resume) page=std::min(int(pages.size())-1,progress->page);
        remember();
    }
    void change(Change event,int fallback=-1) {
        auto *p=workshop.get(book,scene);
        if (p && event.finish) {
            p->finish(); p->save();
            close();
            return;
        }
        if (p && event.battle>=0) {
            auto &battle=p->spec->actions.at(event.battle).battle;
            entry.queue(battle);
            if (entry.request.quest) returning.expect(*p,battle);
        }
        int next=event.target>=0?event.target:fallback;
        if (next>=0) enter(next);
        else if (p && event.fired) {
            auto script=p->expand(book.scenes[scene].text);
            pages=illustrated()?Novel::paginate(script):paginate(script);
            if (illustrated()) picture.enter(scene!=world);
            page=std::min(page,int(pages.size())-1);
            dirty=true;
            remember();
        }
        if (event.suspend) close();
    }
    void start(int target) {
        auto *p=workshop.get(book,target);
        if (!p) { enter(target); return; }
        if (p->complete) p->reset();
        if (p->resume(target)) {
            p->root=target;
            enter(p->current,true);
            return;
        }
        p->root=target;
        auto event=p->signal(Signal::Begin,target);
        if (event.finish) { p->finish(); p->save(); close(); return; }
        enter(event.target>=0?event.target:target);
        if (event.suspend) close();
    }
    void follow(int target) {
        auto *p=workshop.get(book,scene);
        change(p?p->signal(Signal::Choice,scene,target):Change{},target);
    }
    void close() {
        remember();
        auto &u=v.u;
        u.failed=false;
        picture.clear(v);
        media.music(v,{});
        field.clear(v);
        media.collect(v,true);
        v.inlay.release(u,v.destroy);
        if (paused) u.set(speed,nullptr,originalSpeed);
        if (v.handle) {
            auto root=u.gchandle_get_target(v.handle);
            if (Unity::read<Object>(root,16)) u.call(v.destroy,nullptr,{root});
            u.gchandle_free(v.handle);
        }
        v={}; workshop={}; book={}; parent=nullptr; rows.clear();
        scene=world=-1;
        opened=paused=dirty=direct=false;
    }
    bool init(Resolve resolve,Log log) {
        if (!v.init(resolve,log)) return false;
        auto &u=v.u;
        v.v.face=u.call(v.builtin,nullptr,{u.type(v.kFont),u.string_new("Arial.ttf")});
        if (!v.v.face) return false;
        v.v.root=v.object("External Stories");
        if (!v.v.root) return false;
        v.handle=u.gchandle_new(v.v.root,0);
        auto canvas=v.component(v.v.root,v.kCanvas);
        u.set(v.renderMode,canvas,0);
        u.set(v.order,canvas,32000);
        v.v.rect=u.call(v.transform,v.v.root);
        v.component(v.v.root,u.klass("UnityEngine.UI","GraphicRaycaster"));
        setUV=u.method(v.inlay.kRaw,"set_uvRect",1);
        rich=u.method(v.kText,"set_supportRichText",1);
        bestFit=u.method(v.kText,"set_resizeTextForBestFit",1);
        minSize=u.method(v.kText,"set_resizeTextMinSize",1);
        maxSize=u.method(v.kText,"set_resizeTextMaxSize",1);
        auto time=u.klass("UnityEngine","Time");
        speed=u.method(time,"set_timeScale",1);
        originalSpeed=u.value<float>(u.call(u.method(time,"get_timeScale")));
        return !u.failed;
    }
    Piece rect(float x,float y,float w,float h,Colour c) {
        return v.piece(parent,x+w/2-640,360-y-h/2,w,h,c);
    }
    Piece label(float x,float y,float w,float h,const string &s,int pt,Colour c=paper,int align=3) {
        auto p=v.piece(parent,x+w/2-640,360-y-h/2,w,h,c,"",pt);
        auto &u=v.u;
        u.set(rich,p.graphic,false);
        u.set(v.align,p.graphic,align);
        u.set(bestFit,p.graphic,true);
        u.set(minSize,p.graphic,std::max(1,int(pt*scale*.48f)));
        u.set(maxSize,p.graphic,std::max(2,int(pt*scale)));
        u.call(v.text,p.graphic,{u.string_new(s.c_str())});
        return p;
    }
    Piece image(const string &name,float x,float y,float w,float h) {
        if (name.empty()) return {};
        auto &tex=media.load(v,name);
        auto piece=v.piece(parent,x-640,360-y,w,h);
        piece.graphic=v.component(piece.obj,v.inlay.kRaw);
        v.u.set(v.raycast,piece.graphic,false);
        if (auto obj=tex.object.get(v.u)) v.u.call(v.inlay.setTexture,piece.graphic,{obj});
        else v.show(piece,false);
        return piece;
    }
    void row(int i,float x,float y,float w,float h,const string &s) {
        auto bg=rect(x,y,w,h,shade);
        auto text=label(x+20,y+2,w-38,h-4,s,20);
        rows.push_back({bg,text,i,x,y,w,h});
    }
    // A touch screen has no up/down keys to move past the last visible row.
    // Use the same coordinates for layout and hit testing on all aspect ratios.
    bool pager(bool draw,float x=0,float y=0) {
        if (!touch() || (scene>=0 && more())) return false;
        int count=scene<0 ? int(book.menu.size()) : int(book.scenes[scene].choices.size());
        int size=scene<0?5:4;
        if (count<=size) return false;
        // Picturebook choices form a column in the centre. Page below it.
        float top=scene<0?568:illustrated()?590:370;
        float left=scene<0?107:illustrated()?430:784;
        int last=(count-1)/size;
        for (int side=0;side<2;++side) {
            float start=left+side*216;
            if (draw) {
                rect(start,top,204,50,shade);
                label(start,top,204,50,side?"Next":"Previous",19,paper,4);
            } else if (x>=start && x<=start+204 && y>=top && y<=top+50) {
                cursor=((cursor/size+(side?1:last))%(last+1))*size;
                dirty=true;
                return true;
            }
        }
        return false;
    }
    void menu() {
        int target=book.menu[cursor].target;
        auto &start=book.scenes[target];
        auto *p=workshop.get(book,target);
        if (!start.image.empty()) image(start.image,640,360,1280,720);
        if (workshop.spatial(book,target)) workshop.background(*this,target,true);
        else if (start.walk.spatial()) {
            spatial(start.walk);
            field.frame(v,float(start.walk.spawn),float(start.walk.spawn)-186,1,0,false);
        } else if (start.walk.width) image(start.walk.deck,start.walk.width/2.f,360,float(start.walk.width),720);
        rect(0,0,1280,720,{.07f,.07f,.065f,.30f});
        if (p && p->current>=0) {
            rect(824,36,253,37,shade);
            label(824,37,253,37,workshop.confirmation==cursor?"Confirm restart":
                touch()?"Restart quest":"9      Restart quest",16,paper,4);
        }
        if (book.menu.size()==1) {
            rect(0,226,602,248,{.056f,.056f,.052f,.86f});
            rect(64,258,10,10,paper);
            label(91,248,372,30,entry.subquests?"S U B Q U E S T":"S I D E   S T O R Y",15,paper);
            rect(64,286,474,1,mist);
            label(64,300,477,56,book.menu[0].label,38);
            label(66,358,474,40,book.menu[0].description,20,paper);
            row(0,65,408,263,42,p && p->resume(target)?"Continue":p && p->complete?"Replay":"Begin");
            return;
        }
        rect(68,76,538,568,shade);
        label(107,109,416,25,entry.subquests?"A R C H I V E     /     S T O R I E S":
              "M E N U     /     E X T R A S",15,mist);
        rect(107,150,460,1,mist);
        int first=cursor/5*5;
        for (int i=first;i<std::min(first+5,int(book.menu.size()));++i) {
            auto &item=book.menu[i];
            auto *saved=workshop.get(book,item.target);
            row(i,107,170.f+(i-first)*57,460,51,item.label+(saved && saved->resume(item.target)?"    /    Continue":""));
        }
        rect(107,468,460,1,mist);
        label(108,478,458,82,book.menu[cursor].description,18);
        if (!pager(true)) {
            label(108,585,375,20,touch()?"Tap a story to begin":"Up / Down     Select          Enter     Start",15,mist);
            label(475,585,90,20,std::to_string(cursor+1)+" / "+std::to_string(book.menu.size()),15,paper,5);
        }
    }
    void spatial(const Walk &w) {
        if (field.name!=w.deck || field.actor!=w.actor) field.init(v,media.dir,w);
        displayField();
    }
    void displayField() {
        auto output=rect(0,0,1280,720,{});
        auto raw=v.component(output.obj,v.inlay.kRaw);
        v.u.call(v.inlay.setTexture,raw,{field.target.get(v.u)});
        v.u.set(v.raycast,raw,false);
    }
    Piece hint,controls,backing;
    void landscape() {
        auto &s=book.scenes[world];
        auto &w=s.walk;
        if (w.spatial()) spatial(w);
        else {
            sky=image(s.image,640,360,1440,720);
            deck=image(w.deck,640,360,float(w.width),720);
            shadow=rect(0,0,w.height*.43f,3,{.07f,.07f,.065f,.5f});
            auto &tex=media.load(v,w.actor);
            actor=image(w.actor,640,360,float(w.height)*tex.w/(tex.h*w.frames),float(w.height));
            spar=image(w.nearLayer,640,360,float(w.width),720);
        }
        nearStop=-1;
        if (w.illustrated()) return;
        if (scene==world) {
            prompt=rect(0,0,246,40,shade);
            promptText=label(0,0,232,38,"",17,paper,4);
            v.show(prompt,false); v.show(promptText,false);
            backing=rect(0,602,846,94,{.04f,.04f,.04f,.85f});
            hint=label(44,612,776,36,s.text,21);
            controls=label(44,652,786,28,touch()?"Tap to walk, then tap the prompt to examine."
                :"A / D    Move        Shift    Walk        Enter    Examine        Esc    Back",17,paper);
            float dx=340.f/w.width;
            rect(865,659,378,36,{.04f,.04f,.04f,.74f});
            rect(884,677,340,1,mist);
            for (size_t i=0;i<w.stops.size();++i)
                rect(881+dx*w.stops[i].x,674,7,7,visited[world][i]?paper:mist);
        }
    }
    Piece marker;
    bool more() const { return page+1<int(pages.size()); }
    void dialogue() {
        auto &s=book.scenes[scene];
        if (!s.image.empty()) image(s.image,640,360,1280,720);
        if (!s.portrait.empty()) {
            auto &tex=media.load(v,s.portrait);
            float h=std::min(652.f,560.f*tex.h/tex.w);
            image(s.portrait,328,720-h/2,h*tex.w/tex.h,h);
        }
        rect(34,434,1212,252,shade);
        rect(34,434,1212,2,paper);
        label(68,454,644,36,s.speaker.empty()?s.title:s.speaker,23);
        rect(68,498,674,1,mist);
        label(68,511,675,144,pages[page],21,paper,0);
        if (more() || s.choices.empty()) row(0,784,562,426,52,more()?"Continue":(entry.subquests?"Return to Subquests":"Return to Menu"));
        else {
            int first=cursor/4*4;
            pager(true);
            for (int i=first;i<std::min(first+4,int(s.choices.size()));++i)
                row(i,784,452.f+(i-first)*55,426,49,s.choices[i].label);
        }
    }
    void build(Resolve resolve) {
        auto &u=v.u;
        if (parent) {
            auto previous=u.call(u.method(v.kRect,"get_gameObject"),parent);
            u.set(v.active,previous,false);
            u.call(v.destroy,nullptr,{previous});
        }
        rows.clear();
        v.v.w=keys.width; v.v.h=keys.height;
        scale=v.scale=std::min(keys.width/1280.f,keys.height/720.f);
        auto group=v.piece(v.v.rect,0,0,1280,720);
        parent=group.rect;
        auto cover=rect(-1280,-720,3840,2160,{.055f,.055f,.055f,1});
        u.set(v.raycast,cover.graphic,true);
        int preview=scene<0?book.menu[cursor].target:world;
        bool area=workshop.spatial(book,preview);
        if (preview<0 || (!area && !book.scenes[preview].walk.spatial())) field.clear(v);
        // The stock NovelRadioMessage animator and typewriter use scaled time.
        // Return the game to its incoming speed while the picturebook is active.
        bool bookView=illustrated();
        if (paused==bookView) {
            u.set(speed,nullptr,bookView?originalSpeed:0.f);
            if (!u.failed) paused=!bookView;
        }
        if (!bookView && picture.world>=0) picture.clear(v);
        if (scene<0) menu();
        else {
            auto *p=workshop.get(book,scene);
            auto *screen=workshop.screen(book,scene);
            if (bookView) picture.build(*this,resolve);
            else if (area) workshop.background(*this,world,false);
            else if (world>=0) landscape();
            if (screen && screen->custom) image(book.scenes[scene].image,640,360,1280,720);
            else if (!bookView) {
                if (scene!=world) dialogue();
                else if (!area) marker=rect(0,0,3,21,paper);
                rect(38,36,275,37,shade);
                label(52,37,250,35,book.scenes[scene].title,17);
            }
            if (p) {
                workshop.widgets(*this,*p,*screen);
                if (p->unsaved || p->recovered) {
                    rect(376,36,528,37,shade);
                    label(376,37,528,37,p->unsaved?"Progress unavailable. Check the local save and sign in again.":
                          "Restored quest from the last readable checkpoint.",16,paper,4);
                }
            }
        }
        if (!bookView) {
            rect(1091,36,151,37,shade);
            label(1091,37,151,37,scene<0?(entry.subquests?"Subquests":"Menu"):"Back",16,paper,4);
        }
        // Mask overscan from moving layers on non-16:9 displays.
        for (int x:{-1280,1280}) rect(float(x),0,1280,720,{0,0,0,1});
        for (int y:{-720,720}) rect(0,float(y),1280,720,{0,0,0,1});
        media.collect(v);
        int track=bookView && book.scenes[scene].music.empty()?world:scene;
        media.music(v,track<0?string{}:book.scenes[track].music);
        dirty=false;
    }
    void walk(float x,float y) {
        auto &w=book.scenes[world].walk;
        float before=playerX,dt=std::clamp(keys.dt,0.f,.06f);
        if (scene==world) {
            float dx=(int(keys.right)-int(keys.left))*(keys.slow?148.f:374.f)*dt;
            if (keys.click && y<634) destination=(x-640)/(w.spatial()?1.44f:1.f)+camera;
            if (keys.click && y>=659 && y<=695 && x>=865 && x<=1243) {
                destination=std::clamp((x-884)/340*w.width,float(w.left),float(w.right));
                float best=10;
                for (const auto &stop:w.stops) {
                    float distance=std::abs(x-884-340.f*stop.x/w.width);
                    if (distance<best) { destination=float(stop.x); best=distance; }
                }
            }
            if (keys.left || keys.right) destination=-1;
            if (destination>=0) dx=std::clamp(destination-playerX,-255*dt,255*dt);
            playerX=std::clamp(playerX+dx,float(w.left),float(w.right));
            camera+=std::min(1.f,dt*7)*(std::clamp(playerX,640.f,w.width-640.f)-camera);
        }
        float shift=playerX-before;
        travel+=std::abs(shift);
        if (shift) facing=shift>0 ? 1 : -1;
        if (w.spatial()) field.frame(v,playerX,camera,facing,travel,shift!=0);
        else {
            int frame=shift && w.frames>1 ? 1+int(travel/16)%(w.frames-1) : 0;
            struct UV { float x,y,w,h; };
            v.u.set(setUV,actor.graphic,UV{(frame+int(facing<0))/float(w.frames),0,facing/float(w.frames),1});
            float offset=w.width/2.f-camera,px=playerX-camera;
            v.move(deck,offset,0);
            if (sky.obj) v.move(sky,offset*144.f/w.width,0);
            if (spar.obj) v.move(spar,offset*1.1f,0);
            v.move(actor,px,360-w.floor+w.height/2.f);
            v.move(shadow,px,360-w.floor);
        }
        if (scene!=world) return;
        hintTime-=dt;
        v.show(backing,hintTime>0);
        v.show(hint,hintTime>0);
        v.show(controls,hintTime>0);
        v.move(marker,244+340*playerX/w.width,-317);
        float dist=135;
        int nearest=-1;
        for (int i=0;i<int(w.stops.size());++i) {
            float delta=std::abs(playerX-w.stops[i].x);
            if (delta<dist) { nearest=i; dist=delta; }
        }
        if (nearest!=nearStop) {
            nearStop=nearest;
            v.show(prompt,nearest>=0); v.show(promptText,nearest>=0);
            if (nearest>=0) v.u.call(v.text,promptText.graphic,{
                v.u.string_new(((touch()?"":"Enter    /    ")+w.stops[nearest].label).c_str())});
        }
        if (nearest<0) return;
        float cx=std::clamp((w.stops[nearest].x-camera)*(w.spatial()?1.28f:1.f),-493.f,493.f);
        float cy=w.spatial()?145.f:std::clamp(360.f-w.floor+w.height+63,-195.f,226.f);
        v.move(prompt,cx,cy); v.move(promptText,cx,cy);
        if (keys.choose || (keys.click && std::abs(x-640-cx)<123 && std::abs(360-y-cy)<21)) {
            visited[world][nearest]=true;
            follow(w.stops[nearest].target);
        }
    }
    void choose(float x,float y) {
        if (scene<0 && ((keys.bindings&(1<<9)) || (keys.click && x>=824 && x<1077 && y>=36 && y<=73))) {
            auto *p=workshop.get(book,book.menu[cursor].target);
            if (p && p->current>=0) {
                if (workshop.confirmation==cursor) {
                    p->reset(); p->save();
                    workshop.confirmation=workshop.area=-1;
                } else workshop.confirmation=cursor;
                dirty=true;
                return;
            }
        }
        if (workshop.confirmation>=0 && (keys.click || keys.up || keys.down || keys.choose)) {
            workshop.confirmation=-1;
            dirty=true;
        }
        if (keys.click && pager(false,x,y)) return;
        bool select=keys.choose;
        int next=cursor;
        int count=scene<0 ? int(book.menu.size()) : more()?1:std::max(1,int(book.scenes[scene].choices.size()));
        if (keys.down || keys.up) next=(cursor+count+int(keys.down)-int(keys.up))%count;
        for (auto &r:rows) {
            if ((keys.click || x!=prevX || y!=prevY) && x>=r.x && x<=r.x+r.w && y>=r.y && y<=r.y+r.h) {
                next=r.index;
                select|=keys.click;
            }
        }
        if (next!=cursor && (scene<0 || next/4!=cursor/4)) dirty=true;
        bool changed=next!=cursor;
        cursor=next;
        for (auto &r:rows) {
            if (illustrated()) {
                if (!changed) continue;
                picture.skin.style(v,r.body,r.index==cursor);
                if (picture.skin.font.id) {
                    v.u.set(v.tmpColour,r.label.graphic,r.index==cursor?ink:paper);
                    continue;
                }
            } else v.paint(r.body,r.index==cursor?paper:Colour{.33f,.33f,.31f,.42f});
            v.paint(r.label,r.index==cursor?ink:paper);
        }
        if (!select) return;
        if (scene<0) start(book.menu[cursor].target);
        else if (more()) { ++page; dirty=true; cursor=0; remember(); }
        else if (!book.scenes[scene].choices.empty()) follow(book.scenes[scene].choices[cursor].target);
        else {
            if (auto p=workshop.get(book,scene)) { p->finish(); p->save(); }
            close();
        }
    }
    void render(Resolve resolve,Log log) {
        if (keys.width<=0 || keys.height<=0) return;
        try {
            if (!opened) {
                entry.refresh(directory(),keys,resolve,log);
                returnToQuest();
                return;
            }
            if (!v.handle && !init(resolve,log)) { log("External stories: canvas unavailable"); close(); return; }
            if (!Unity::read<Object>(v.v.root,16) || (keys.back && scene<0)) { close(); return; }
            if (keys.back) {
                if (workshop.focus>=0 && !workshop.screen(book,scene)->custom) {
                    workshop.focus=-1;
                    dirty=true;
                    return;
                }
                if (direct || illustrated()) close();
                else enter(!workshop.get(book,scene) && world>=0 && scene!=world?world:-1);
                return;
            }
            if (dirty || keys.width!=v.v.w || keys.height!=v.v.h) build(resolve);
            float x=640+(keys.x-keys.width/2.f)/scale;
            float y=360-(keys.y-keys.height/2.f)/scale;
            bool leave=illustrated() ? x>=1140 && x<=1266 && y>=12 && y<=84 :
                                      x>=1091 && x<=1242 && y>=36 && y<=73;
            if (keys.click && leave) {
                if (illustrated()) picture.leave(v,keys);
                else if (scene<0 || direct) close();
                else enter(!workshop.get(book,scene) && world>=0 && scene!=world?world:-1);
                return;
            }
            auto *p=workshop.get(book,scene);
            auto *screen=workshop.screen(book,scene);
            float dt=keys.inactive?0:std::clamp(keys.dt,0.f,.1f);
            if (p && !keys.inactive) {
                if ((workshop.sinceSave+=dt)>=2) {
                    if (!p->profile.empty() && signedIn(p->folder)!=p->profile) { close(); return; }
                    remember();
                }
                int action=workshop.button(*screen,*p,keys,x,y);
                if (action<0 && workshop.navigate(*screen,*p,keys)) { dirty=true; return; }
                if (action<0 && workshop.focus>=0 && keys.choose) action=screen->widgets.at(workshop.focus).action;
                if (action>=0) { change(p->apply(action)); return; }
                if (workshop.focus>=0 && !screen->custom) return;
                auto event=workshop.tick(*screen,*p,dt);
                if (event.fired) { change(event); return; }
            }
            if (illustrated()) picture.update(*this,resolve,x,y,dt);
            else if (workshop.spatial(book,world)) {
                if (!keys.inactive) {
                    auto event=workshop.explore(*this,x,y,dt);
                    if (event.fired) { change(event); return; }
                }
            } else if (world>=0) walk(x,y);
            if (opened && !dirty && !illustrated() && (scene<0 || (world!=scene && !(screen && screen->custom)))) choose(x,y);
            prevX=x; prevY=y;
            if (opened) media.poll(v);
            if (v.u.failed) { log("External stories: view failure"); close(); }
        } catch (const std::exception &error) {
            log(error.what());
            close();
        }
    }
};
} // namespace reincomp::stories
