#pragma once
#include "mod_novel.h"
#include "mod_story_input.h"

namespace reincomp::stories {
// The path and stop positions are in deck pixels, independent of the
// device resolution, camera position and the current push-in.
struct BookMotion {
    float velocity=0,zoom=1,time=0;
    int approached=-1,focus=-1;
    bool pointer=false,drag=false;
    float downX=0;

    static float markerY(const Walk &w,int i) {
        auto y=w.picture.cues[i].y;
        return y<0 ? std::clamp(w.picture.floor(float(w.stops[i].x))-w.height-62,85.f,615.f) : float(y);
    }
    static int firstUnread(const std::vector<bool> &read) {
        auto it=std::find(read.begin(),read.end(),false);
        return it==read.end()?-1:int(it-read.begin());
    }
    float screenX(float x,float camera) const { return 640+(x-camera)*zoom; }
    float screenY(float y) const { return 360+(y-360)*zoom; }
    void pause() { pointer=drag=false; approached=-1; velocity=0; }
    int move(const Walk &w,const std::vector<bool> &read,const Input &input,float x,float y,float dt,
             float &at,float camera,float &to,int &facing,float &travel) {
        const auto &book=w.picture;
        int first=firstUnread(read);
        auto available=[&](int i){return !read[i] && (!book.sequence || i==first);};
        float axis=float(int(input.right)-int(input.left));
        if (input.click) {
            pointer=!input.release; drag=false; downX=x;
            to=std::clamp(camera+(x-640)/zoom,float(w.left),float(w.right));
            approached=-1;
            float best=60*60;
            for (int i=0;i<int(w.stops.size());++i) if (available(i)) {
                float dx=x-screenX(float(w.stops[i].x),camera),dy=y-screenY(markerY(w,i));
                if (dx*dx+dy*dy<best) {
                    best=dx*dx+dy*dy;
                    approached=i;
                    to=float(w.stops[i].x);
                }
            }
        }
        if (input.left || input.right || input.release) pointer=drag=false;
        if (pointer && std::abs(x-downX)>18) drag=true;
        if (input.dragX!=0) { drag=true; axis=input.dragX; }
        else if (pointer && drag) axis=std::clamp((x-downX)/100.f,-1.f,1.f);
        if (!pointer) drag=false;
        if (axis!=0 || drag) { to=-1; approached=-1; }
        if (to>=0) axis=std::clamp((to-at)/42.f,-1.f,1.f);
        float speed=book.speed*(input.slow?.48f:1.f);
        float accel=dt*book.speed*(axis==0?11.f:7.f);
        velocity+=std::clamp(speed*axis-velocity,-accel,accel);
        float before=at;
        at+=velocity*dt;
        if (to>=0 && (std::abs(to-at)<1 || (before-to)*(at-to)<=0)) {
            at=to; to=-1; velocity=0;
        }
        // An ordered stop cannot be missed by tapping the far edge of the level.
        if (book.sequence && first>=0) {
            const auto &p=w.stops[first];
            float side=(first?w.stops[first-1].x:w.spawn)<=p.x?1.f:-1.f;
            float limit=p.x+side*book.cues[first].radius*.65f;
            if ((at-limit)*side>0 && (at-before)*side>0) at=side>0?std::max(before,limit):std::min(before,limit);
        }
        at=std::clamp(at,float(w.left),float(w.right));
        float step=at-before;
        if (std::abs(step)>.001f) {
            facing=step>0?1:-1;
            travel+=std::hypot(step,book.floor(at)-book.floor(before));
        } else velocity=0;

        int hit=-1;
        float nearest=1e6f;
        for (int i=0;i<int(w.stops.size());++i) if (available(i)) {
            const auto &cue=book.cues[i];
            float pos=float(w.stops[i].x),distance=std::abs(at-pos);
            if ((cue.enter || i==approached || input.choose) && distance<nearest &&
                (distance<=cue.radius || (before-pos)*(at-pos)<=0)) {
                hit=i;
                nearest=distance;
            }
        }
        if (hit>=0) { pause(); focus=hit; to=-1; }
        return hit;
    }
    void track(const Walk &w,float at,bool reading,float dt,float &camera) {
        time+=dt;
        float target=1,centre=at;
        if (reading && focus>=0) {
            target=.01f*w.picture.cues[focus].zoom;
            centre+=(w.stops[focus].x-at)*.35f;
        }
        zoom+=(target-zoom)*(1-std::exp(-3.4f*dt));
        float limit=640/zoom;
        camera+=(centre-camera)*(1-std::exp(-(reading?3.5f:6.f)*dt));
        camera=std::clamp(camera,limit,w.width-limit);
    }
};

// Keep the built-in sprites in the installed game. A story can run while its
// atlas loads, and exiting never disposes an atlas that the game already owned.
struct PicturebookSkin {
    Handle factory,key,light,dark,inspect,automatic,font;
    Object setSprite=nullptr;
    int kind=0,positive=0,negative=0,question=0,exclamation=0;
    bool owned=false,loading=false;
    float elapsed=0;

    void begin(View &v,bunker::battle::Resolve resolve) {
        auto get=reinterpret_cast<void (*)(Object,Object)>(resolve("il2cpp_field_static_get_value"));
        if (!get) return;
        Unity u=v.u;
        auto atlas=u.klass("Dark.Factory","FactorySpriteAtlas");
        auto instance=u.call(u.method(atlas,"get_Instance"));
        constexpr auto space="Dark.View.HeadUpDisplay";
        auto ids=u.klass(space,"HeadUpDisplayCommonSpriteId");
        auto value=[&](Object cls,const char *name,int &out) {
            auto f=cls ? u.class_get_field_from_name(cls,name) : nullptr;
            if (f) get(f,&out);
        };
        value(u.klass(space,"SpriteAtlasType"),"Picturebook",kind);
        value(ids,"parts_button_picturebook_monologue_positive",positive);
        value(ids,"parts_button_picturebook_monologue_negative",negative);
        value(ids,"picturebook_access_icon_question",question);
        value(ids,"picturebook_access_icon_exclamation",exclamation);
        if (!instance || !kind || !positive || !negative || u.failed) return;
        auto name=u.call(u.method(atlas,"CreateKey",1),nullptr,{&kind});
        setSprite=u.method(v.kImage,"set_sprite",1);
        if (!name || u.failed) return;
        factory.reset(u,instance);
        key.reset(u,name);
        if (!u.value<bool>(Novel::call(u,instance,"ExistAsset",{name}))) {
            Novel::call(u,instance,"CreateAsset",{name,&kind,nullptr,nullptr});
            owned=!u.failed;
        }
        loading=!u.failed;
    }
    bool ready(View &v,float dt) {
        if (!loading) return false;
        Unity u=v.u;
        auto instance=factory.get(u);
        if (!u.value<bool>(Novel::call(u,instance,"ExistAsset",{key.get(u)}))) {
            if (u.failed || (elapsed+=dt)>10.f) loading=false;
            return false;
        }
        loading=false;
        auto sprite=[&](int id,Handle &link) {
            Object result=nullptr;
            if (id) Novel::call(u,instance,"TryGetSpriteAsset",{&kind,&id,&result});
            if (result) link.reset(u,result);
        };
        sprite(positive,light); sprite(negative,dark);
        sprite(question,inspect); sprite(exclamation,automatic);
        return true;
    }
    void clear(View &v) {
        auto &u=v.u;
        for (auto p:{&light,&dark,&inspect,&automatic}) p->destroy(v);
        Unity local=u;
        local.failed=false;
        if (owned) Novel::call(local,factory.get(u),"DisposeSpriteAtlas",{&kind});
        factory.reset(u); key.reset(u); font.reset(u);
        *this={};
    }
    template<class Host>
    Piece icon(Host &h,bool enter) {
        auto &v=h.v;
        auto shape=(enter?automatic:inspect).get(v.u);
        if (!shape) return v.motif(h.parent,0,0,56,56,bunker::battle::Inlay::Lock);
        auto item=v.piece(h.parent,0,0,82,82,bunker::battle::neutral);
        v.u.call(setSprite,item.graphic,{shape});
        return item;
    }
    void style(View &v,Piece &body,bool selected) {
        if (light.id && dark.id) {
            auto sprite=(selected?light:dark).get(v.u);
            v.u.call(setSprite,body.graphic,{sprite});
        } else {
            using Inlay=bunker::battle::Inlay;
            auto texture=v.inlay.texture(v.u,selected?Inlay::Cue:Inlay::Label,462,81);
            v.u.call(v.inlay.setTexture,body.graphic,{texture});
        }
    }
    // Text labels use the typeface that was active during the preceding page.
    template<class Host>
    Piece caption(Host &h,float x,float y,float width,float height,const string &text,int size,Colour ink) {
        auto &v=h.v;
        auto &u=v.u;
        auto face=font.get(u);
        if (!face) return h.label(x,y,width,height,text,size,ink,4);
        auto saved=v.v.face;
        v.v.face=face; v.v.gameFont=true;
        auto label=v.piece(h.parent,x+width/2-640,360-y-height/2,width,height,ink,"",size);
        v.v.gameFont=false; v.v.face=saved;
        auto cls=v.tmp;
        u.set(u.method(cls,"set_richText",1),label.graphic,false);
        u.set(u.method(cls,"set_fontSizeMin",1),label.graphic,size*v.scale*.55f);
        u.set(u.method(cls,"set_fontSizeMax",1),label.graphic,size*v.scale);
        u.set(u.method(cls,"set_enableAutoSizing",1),label.graphic,true);
        u.call(v.tmpText,label.graphic,{u.string_new(text.c_str())});
        return label;
    }
};

struct IllustratedWalk {
    PicturebookSkin skin;
    BookMotion motion;
    Novel novel;
    Piece stage,shade,veil,guide,fallback;
    std::vector<Piece> marks;
    Object setScale=nullptr;
    int world=-1,frame=-1;
    float dim=0,fade=1,delay=0;
    enum Step { WalkRoute, Focus, Reading, Plain, Options, Exit, Leave } step=WalkRoute;
    bool awaitRelease=false;
    void leave(View &v,const Input &keys) {
        // Keep the raycast cover through the release. The Subquests close
        // button sits directly beneath this corner on a 16:9 display.
        motion.pause();
        novel.clear(v);
        awaitRelease=!keys.release;
        step=Leave;
        fade=0;
    }

    void clear(View &v) {
        novel.clear(v);
        skin.clear(v);
        *this={};
    }
    void enter(bool reading) {
        motion.pause();
        step=reading?Focus:WalkRoute;
        delay=.26f;
        frame=-1;
    }
    template<class Host>
    void build(Host &h,bunker::battle::Resolve resolve) {
        auto &v=h.v;
        auto &u=v.u;
        if (world!=h.world) {
            clear(v);
            world=h.world;
            skin.begin(v,resolve);
            enter(world!=h.scene);
        }
        if (step!=Reading) novel.clear(v);
        auto &w=h.book.scenes[world].walk;
        auto &p=w.picture;
        setScale=u.method(v.kRect,"set_localScale",1);
        // Zoom the scenery as a single layer. Keep the game's text crisp.
        auto root=h.parent;
        stage=v.piece(root,0,0,1280,720);
        h.parent=stage.rect;
        h.landscape();
        h.parent=root;
        frame=-1;
        if (!p.frame.empty()) h.image(p.frame,640,360,1280,720);
        shade=h.rect(0,0,1280,720,{.025f,.021f,.02f,.01f});
        marks.clear();
        if (step==WalkRoute) {
            for (size_t i=0;i<w.stops.size();++i) {
                Piece mark=p.marker.empty()?skin.icon(h,p.cues[i].enter):h.image(p.marker,640,360,72,72);
                marks.push_back(mark);
            }
            auto &hint=h.book.scenes[world].text;
            guide=hint.empty()?Piece{}:h.label(140,634,1000,38,hint,21,Host::paper,4);
        }
        if (step==Options) {
            auto &choices=h.book.scenes[h.scene].choices;
            int count=int(choices.size()),first=h.cursor/4*4;
            for (int i=first;i<std::min(first+4,count);++i) {
                float y=(h.touch() && count>4 ? 470.f : 564.f)-86.f*(std::min(first+4,count)-1-i);
                auto body=skin.light.id && skin.dark.id ?
                    v.piece(root,0,319.5f-y,462,81,bunker::battle::neutral) :
                    v.motif(root,0,319.5f-y,462,81,bunker::battle::Inlay::Label);
                skin.style(v,body,h.cursor==i);
                auto text=skin.caption(h,439,y+9,402,63,choices[i].label,26,h.cursor==i?Host::ink:Host::paper);
                h.rows.push_back({body,text,i,409,y,462,81});
            }
            h.pager(true);
        }
        if (step==Plain) {
            fallback=h.label(74,124,1132,330,h.pages[h.page],30,{1,1,1,1},0);
            v.motif(root,531,-232,52,52,bunker::battle::Inlay::Lock);
        }
        v.motif(root,563,312,102,36,bunker::battle::Inlay::Button);
        h.label(1159,30,88,36,"EXIT",18,Host::paper,4);
        veil=h.rect(0,0,1280,720,{0,0,0,1});
    }
    static void place(View &v,Piece &piece,float x,float y) {
        if (!piece.obj) return;
        bunker::battle::Point xy{x*v.scale,y*v.scale};
        if (xy.x!=piece.xy.x || xy.y!=piece.xy.y) v.u.set(v.position,piece.rect,xy);
        piece.xy=xy;
    }
    template<class Host>
    void draw(Host &h,float dt) {
        auto &v=h.v;
        auto &w=h.book.scenes[world].walk;
        auto &p=w.picture;
        bool walking=step==WalkRoute;
        motion.track(w,h.playerX,!walking,dt,h.camera);
        v.u.set(setScale,stage.rect,bunker::battle::Vec3{motion.zoom,motion.zoom,1});
        float offset=w.width/2.f-h.camera;
        place(v,h.deck,offset,0);
        place(v,h.sky,offset*144.f/w.width,0);
        place(v,h.spar,offset*1.10f,0);
        float foot=360-p.floor(h.playerX),px=h.playerX-h.camera;
        place(v,h.actor,px,foot+w.height*.5f);
        place(v,h.shadow,px,foot);
        int pose=walking && std::abs(motion.velocity)>1 && w.frames>1?
            1+int(h.travel*(w.frames-1)/p.stride)%(w.frames-1):0;
        int key=2*pose+(h.facing<0);
        if (key!=frame) {
            struct UV { float x,y,w,h; };
            v.u.set(h.setUV,h.actor.graphic,UV{(pose+int(h.facing<0))/float(w.frames),0,h.facing/float(w.frames),1});
            frame=key;
        }
        dim+=((walking?0.f:.48f)-dim)*(1-std::exp(-7.f*dt));
        v.paint(shade,{.025f,.021f,.02f,dim});
        fade=std::clamp(fade+((step==Exit || step==Leave)?2.f:-1.5f)*dt,0.f,1.f);
        v.paint(veil,{0,0,0,fade});
        if (!walking) return;
        auto &read=h.visited[world];
        int next=BookMotion::firstUnread(read);
        for (int i=0;i<int(marks.size());++i) {
            auto &mark=marks[i];
            float x=motion.screenX(float(w.stops[i].x),h.camera);
            bool visible=!read[i] && (!p.sequence || i==next) && x>-48 && x<1328;
            v.show(mark,visible);
            if (!visible) continue;
            float y=motion.screenY(BookMotion::markerY(w,i));
            place(v,mark,x-640,360-y+4*std::sin(motion.time*2.7f));
            bool inReach=std::abs(h.playerX-w.stops[i].x)<=p.cues[i].radius;
            v.paint(mark,{1,1,1,inReach?1.f:.82f});
        }
        h.hintTime-=dt;
        if (guide.obj) v.show(guide,h.hintTime>0);
    }

    template<class Host>
    void advance(Host &h) {
        if (novel.player.id && !skin.font.id) {
            Unity u=h.v.u;
            auto text=Novel::field(u,novel.player.get(u),"_textMeshProUgui");
            if (text) skin.font.reset(u,u.call(h.v.readFace,text));
        }
        novel.clear(h.v);
        const auto &s=h.book.scenes[h.scene];
        if (h.more()) {
            ++h.page; h.remember();
            step=Focus; delay=.12f; h.dirty=true;
        } else if (s.choices.size()==1) {
            h.follow(s.choices[0].target);
        } else if (!s.choices.empty()) {
            step=Options; h.dirty=true;
        } else step=Exit;
    }
    template<class Host>
    void update(Host &h,bunker::battle::Resolve resolve,float x,float y,float dt) {
        auto &v=h.v;
        auto &keys=h.keys;
        auto &w=h.book.scenes[world].walk;
        if (keys.inactive) { motion.pause(); awaitRelease=false; return; }
        if (keys.release) awaitRelease=false;
        if (skin.ready(v,dt) && (step==Options || (step==WalkRoute && w.picture.marker.empty()))) {
            h.dirty=true;
            return;
        }
        draw(h,dt);
        if (step==WalkRoute) {
            int stop=motion.move(w,h.visited[world],keys,x,y,dt,h.playerX,h.camera,h.destination,h.facing,h.travel);
            if (stop>=0) {
                h.visited[world][stop]=true;
                h.follow(w.stops[stop].target);
            }
        } else if (step==Focus) {
            if ((delay-=dt)>0) return;
            if (h.pages[h.page].empty()) { advance(h); return; }
            if (novel.play(v,resolve,h.pages[h.page])) { step=Reading; return; }
            step=Plain; h.dirty=true;
            if (v.u.report) v.u.report("External stories: native text unavailable, using plain text");
        } else if (step==Reading) {
            auto status=novel.update(v,keys.choose || keys.click,dt);
            if (status==Novel::Status::Finished) advance(h);
            if (status==Novel::Status::Unavailable) {
                novel.clear(v);
                step=Plain; h.dirty=true;
                if (v.u.report) v.u.report("External stories: message interrupted, using plain text");
            }
        } else if (step==Plain) {
            if (keys.choose || keys.click) advance(h);
        } else if (step==Options) h.choose(x,y);
        else if (fade>=1 && !awaitRelease) {
            if (step==Exit) {
                if (auto progress=h.workshop.get(h.book,h.scene)) { progress->finish(); progress->save(); }
            }
            h.close();
        }
    }
};
} // namespace reincomp::stories
