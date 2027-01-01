// A screen-space canvas shared by the native and translated players. The
// scene camera projects the actual fighters each frame, including during
// attack animations. Only the mobile action buttons receive pointer hits.
#pragma once

#include "real_time_battle.h"
#include "real_time_art.h"
#include "real_time_touch.h"
#include "../mods/mod_quick_view.h"
#include <cmath>
#include <string_view>

namespace bunker::battle {
struct Point { float x, y; };
struct Vec3 { float x, y, z; };
struct Colour { float r,g,b,a; };
constexpr Colour paper{.96f,.93f,.84f,1.f}, ivory{.91f,.87f,.74f,1.f};
constexpr Colour brass{.83f,.75f,.56f,1.f}, soot{.13f,.12f,.10f,1.f};
constexpr Colour grey{.73f,.70f,.64f,1.f}, neutral{1,1,1,1};

// The game's own battle sounds for the dodge prompt and an assist switch.
enum Chime { Warn, Slip, Chimes };
constexpr std::u16string_view chimeClips[Chimes]{u"se_bt_warning_01",u"se_bt_avoid_01"};

struct View {
    Unity u{};
    TouchLayout touchUI{};
    unsigned touched=0;
    const char *note=nullptr;  // a few words under the controls, while they are set
    Inlay inlay;
    Object kObject{}, kCanvas{}, kText{}, kImage{}, kRect{}, kFont{};
    Object create{}, add{}, parent{}, active{}, transform{}, position{}, size{}, angles{};
    Object destroy{}, builtin{}, renderMode{}, order{}, text{}, align{}, font{}, fontSize{}, style{};
    Object colour{}, raycast{}, width{}, height{}, main{}, project{}, world{}, actorMap{}, lookup{};
    Object controller{}, accessor{}, head{}, chest{}, actorPos{};
    Object presenters{}, find{}, loss{}, stretch{}, componentTr{};
    Object waveViews{}, readFace{}, tmp{}, tmpColour{}, tmpText{}, tmpSize{}, tmpFont{}, tmpAlign{}, wrapping{}, spacing{};
    size_t waveCount{};
    size_t presenterIndex = 0;
    bool prepared = false, visible = false;

    bool init(Resolve resolve, Log log) {
        if (prepared || u.failed) return !u.failed;
        prepared = true;
        if (!u.init(resolve,log)) return false;
        inlay.init(u,resolve);
        constexpr auto engine = "UnityEngine", ui = "UnityEngine.UI", tb = "Dark.Game.TurnBattle";
        kObject = u.klass(engine,"GameObject");
        kCanvas = u.klass(engine,"Canvas");
        kText = u.klass(ui,"Text");
        auto wave=u.klass("Dark.View.HeadUpDisplay","BattleWaveView");
        waveViews=u.type(wave);
        waveCount=u.offset(wave,"_currentWave");
        auto label=u.klass("TMPro","TMP_Text");
        tmp=u.klass("TMPro","TextMeshProUGUI");
        readFace=u.method(label,"get_font");
        tmpFont=u.method(label,"set_font",1);
        tmpSize=u.method(label,"set_fontSize",1);
        tmpText=u.method(label,"set_text",1);
        tmpAlign=u.method(label,"set_alignment",1);
        tmpColour=u.method(label,"set_color",1);
        wrapping=u.method(label,"set_enableWordWrapping",1);
        spacing=u.method(label,"set_characterSpacing",1);
        kImage = u.klass(ui,"Image");
        kRect = u.klass(engine,"RectTransform");
        kFont = u.klass(engine,"Font");
        auto graphic = u.klass(ui,"Graphic"), tr = u.klass(engine,"Transform");
        auto screen = u.klass(engine,"Screen"), camera = u.klass(engine,"Camera");
        create = u.method(kObject,".ctor",1);
        add = u.method(kObject,"AddComponent",1);
        parent = u.method(tr,"SetParent",2);
        active = u.method(kObject,"SetActive",1);
        transform = u.method(kObject,"get_transform");
        componentTr = u.method(u.klass(engine,"Component"),"get_transform");
        destroy = u.method(u.klass(engine,"Object"),"Destroy",1);
        auto portrait = u.klass("Dark.View.HeadUpDisplay","BattleAllyCostumeSkillPresenter");
        presenters = u.type(portrait);
        presenterIndex = u.offset(portrait,"_actorIndex");
        find = u.method(u.klass(engine,"Object"),"FindObjectsOfType",1);
        loss = u.method(tr,"get_lossyScale");
        stretch = u.method(tr,"set_localScale",1);
        position = u.method(kRect,"set_anchoredPosition",1);
        size = u.method(kRect,"set_sizeDelta",1);
        angles = u.method(tr,"set_localEulerAngles",1);
        renderMode = u.method(kCanvas,"set_renderMode",1);
        order = u.method(kCanvas,"set_sortingOrder",1);
        builtin = u.method(u.klass(engine,"Resources"),"GetBuiltinResource",2);
        font = u.method(kText,"set_font",1);
        fontSize = u.method(kText,"set_fontSize",1);
        style = u.method(kText,"set_fontStyle",1);
        text = u.method(kText,"set_text",1);
        align = u.method(kText,"set_alignment",1);
        colour = u.method(graphic,"set_color",1);
        raycast = u.method(graphic,"set_raycastTarget",1);
        width = u.method(screen,"get_width");
        height = u.method(screen,"get_height");
        main = u.method(camera,"get_main");
        project = u.method(camera,"WorldToViewportPoint",1);
        world = u.method(tr,"get_position");
        actorMap = u.method(u.klass(tb,"KernelManagerActor"),"GetManager");
        lookup = u.method(u.klass(tb,"ManagerActor"),"HashToParameter",1);
        controller = u.method(u.klass(tb,"FieldActor"),"FieldTurnBattleActorActorController",1);
        auto ctrl = u.klass("Dark.Animation.Actor","ActorController");
        auto rig = u.klass("Dark.Animation.Actor","ActorAccessor");
        accessor = u.method(ctrl,"get_Accessor");
        actorPos = u.method(ctrl,"get_Position");
        head = u.method(rig,"get_BoneHead");
        chest = u.method(rig,"get_MiddleLocator");
        return !u.failed;
    }

    // The root is scene-local. Its hierarchy owns the child objects. A
    // destroyed Unity object has a null native pointer (m_CachedPtr).
    struct Piece {
        Object obj{}, rect{}, graphic{};
        bool on = false;
        const char *caption = nullptr;
        Colour ink{};
        Point xy{}, dimensions{};
    };
    struct Tag { Piece group, fill, label, pointer, track; };
    struct Hint { Piece group, button, key, caption, line, status; };
    struct Layout {
        QuickView<Piece> quick;
        Object root{}, face{}, rect{};
        Tag self{}, lock{};
        Piece strip{}, alert{}, cue{}, combo{}, note{}, noteText{};
        // Already loaded clips and the game's effects channel, if found.
        Object playSound{};
        uint32_t audioManager=0, chime[Chimes]{};
        bool soundsTried=false;
        int cueSound=0;
        Piece member[3]{}, portrait{}, lockOn{};
        int selected = 0;
        unsigned wave = 0;
        Hint move{}, attack{}, dodge{}, change{}, target{};
        bool gameFont = false;
        int w = 0, h = 0;
        bool touch = false, party = false, pad = false;
    } v;
    uint32_t handle = 0, selected = 0;
    float scale = 1, halfX = 0, halfY = 0;

    void show(Piece &item,bool on) {
        if (item.on != on) u.set(active,item.obj,on);
        item.on = on;
    }
    void move(Piece &item,float x,float y) {
        Point at{std::round(x*scale),std::round(y*scale)};
        if (item.xy.x!=at.x || item.xy.y!=at.y) u.set(position,item.rect,at);
        item.xy = at;
    }
    void resize(Piece &item,float w,float h) {
        Point dim{std::round(w*scale),std::round(h*scale)};
        if (dim.x!=item.dimensions.x || dim.y!=item.dimensions.y) u.set(size,item.rect,dim);
        item.dimensions = dim;
    }
    void paint(Piece &item,Colour c) {
        if (std::memcmp(&item.ink,&c,sizeof c)) u.set(v.gameFont && item.caption ? tmpColour : colour,item.graphic,c);
        item.ink = c;
    }
    void write(Piece &item,const char *s) {
        if (s!=item.caption) u.call(v.gameFont ? tmpText : text,item.graphic,{u.string_new(s)});
        item.caption = s;
    }
    Object object(const char *name) {
        if (u.failed) return nullptr;
        Object obj = u.object_new(kObject);
        if (!obj) { u.error("cannot create",name); return nullptr; }
        u.call(create,obj,{u.string_new(name)});
        return obj;
    }
    Object component(Object obj,Object klass) {
        if (u.failed || !obj) return nullptr;
        Object result = u.call(add,obj,{u.type(klass)});
        if (!result) u.error("cannot add component","");
        return result;
    }
    Piece piece(Object owner,float x,float y,float w,float h,Colour c={},const char *s=nullptr,int pt=15) {
        Piece p{};
        if (!owner || u.failed) return p;
        p.obj = object(s ? "Label" : "Mark");
        p.rect = component(p.obj,kRect);
        bool keep = false;
        u.call(parent,p.rect,{owner,&keep});
        p.on = true;
        move(p,x,y);
        resize(p,w,h);
        if (s || c.a!=0) {
            p.graphic = component(p.obj,s ? (v.gameFont ? tmp : kText) : kImage);
            u.set(raycast,p.graphic,false);
            if (s) {
                if (v.gameFont) {
                    u.call(tmpFont,p.graphic,{v.face});
                    u.set(tmpSize,p.graphic,float(pt)*scale);
                    u.set(tmpAlign,p.graphic,0x202); // Centre, middle
                    u.set(wrapping,p.graphic,false);
                    u.set(spacing,p.graphic,pt>12 ? 2.f : .25f);
                } else {
                    u.call(font,p.graphic,{v.face});
                    u.set(fontSize,p.graphic,int(std::round(pt*scale)));
                    u.set(align,p.graphic,4);
                    u.set(style,p.graphic,0);
                }
                write(p,s);
            }
            paint(p,c);
        }
        return p;
    }

    Piece motif(Object parent,float x,float y,int w,int h,Inlay::Motif shape) {
        Piece item=piece(parent,x,y,float(w),float(h));
        if (u.failed || !item.obj) return item;
        item.graphic=component(item.obj,inlay.kRaw);
        u.set(raycast,item.graphic,false);
        auto texture=inlay.texture(u,shape,w,h);
        if (texture) u.call(inlay.setTexture,item.graphic,{texture});
        item.ink=neutral;
        return item;
    }

    void tag(Tag &t,bool mine) {
        t.group = piece(v.rect,0,0,0,0);
        auto root = t.group.rect;
        const int w = mine ? 66 : 94;
        t.fill=motif(root,0,0,w,24,Inlay::Label);
        t.label=piece(root,0,.5f,float(w),26,paper,mine ? "YOU" : "TARGET",14);
        t.track=piece(root,0,-12,float(w-18),1.8f,mine ? paper : brass);
        t.pointer=motif(root,0,-20,20,20,Inlay::Me);
        if (!mine) {
            // A hollow diamond on the enemy, a solid one on the player.
            show(t.pointer,false);
        }
        show(t.group,false);
    }
    Hint hint(float x,const char *key,const char *title,int keyWidth,int titleWidth,bool status=false) {
        Hint item{};
        item.group=piece(v.strip.rect,x,0,0,0);
        auto root=item.group.rect;
        int h=keyWidth>40 ? 28 : 36;
        float kx=-titleWidth*.5f;
        item.button=motif(root,kx,0,keyWidth,h,Inlay::Button);
        item.key=piece(root,kx,0,float(keyWidth+4),26,ivory,key,keyWidth>40 ? 12 : 15);
        const float centre=keyWidth*.5f+3.f;
        item.caption=piece(root,centre,status ? 7.f : 0.f,float(titleWidth+8),24,paper,title,14);
        if (status) item.status=piece(root,centre,-9,87,17,brass,"Ready",12);
        item.line=piece(root,0,-20,0,1.5f,brass);
        return item;
    }
    void strip(bool pad,bool party) {
        const int extent=party ? 668 : 514;
        // Clear of the game's own MODS, speed, Auto and menu buttons. A screen
        // too narrow for that gets a smaller strip.
        const float k=std::min(1.f,(2*halfX-430.f)/extent);
        v.strip=motif(v.rect,std::min(0.f,halfX-418.f-extent*k*.5f),halfY-8-25*k,extent,50,Inlay::Strip);
        if (k<1) u.set(stretch,v.strip.rect,Vec3{k,k,k});
        auto root=v.strip.rect;
        for (int x : {136,255,373,494}) if (x<extent-24) {
            float at=float(x-extent/2);
            piece(root,at,0,1,24,Colour{.67f,.60f,.47f,.47f});
        }
        v.move=hint(74-extent/2,pad?"LS":"WASD","MOVE",56,48);
        v.attack=hint(196-extent/2,pad?"X":"J","ATTACK",36,64,true);
        v.dodge=hint(313-extent/2,pad?"B":"K","DODGE",36,62,true);
        v.target=hint(432-extent/2,pad?"R3":"T","TARGET",36,63);
        if (party) {
            v.change=hint(575-extent/2,pad?"LB / RB":"Q / E","SWITCH",66,68);
            move(v.change.caption,36,6);
            for (int i=0;i<3;++i) {
                v.member[i]=piece(v.change.group.rect,20.f+16*i,-10,5,5,grey);
                u.set(angles,v.member[i].rect,Vec3{0,0,45});
            }
        }
    }

    void touchStrip(int w,int h,bool party) {
        struct Rect {float x,y,w,h;};
        auto screen=u.klass("UnityEngine","Screen");
        auto safe=u.value<Rect>(u.call(u.method(screen,"get_safeArea")));
        touchUI.fit(w,h,party,safe.w>0 ? w-safe.x-safe.w : 0);
        // A second, outlying finger can act while the original drag steers.
        // The main battle canvas underneath keeps its own stick and skills.
        component(v.root,u.klass("UnityEngine.UI","GraphicRaycaster"));
        float y=halfY-33.f-std::max(0.f,(h-safe.y-safe.h)/scale);
        if (!safe.h) y=halfY-33.f;
        v.strip=motif(v.rect,std::min(0.f,halfX-611.f),y,386,48,Inlay::Strip);
        auto root=v.strip.rect;
        piece(root,-93,0,160,26,paper,"DRAG TO MOVE",16);
        motif(root,0,0,14,14,Inlay::Me);
        piece(root,92,0,162,26,paper,"HOLD TO ATTACK",16);
        for (const auto &b:TouchLayout::buttons) {
            if (b.key==Controls::Next && !party) continue;
            Hint &item=b.key==Controls::Attack ? v.attack : b.key==Controls::Dodge ? v.dodge :
                       b.key==Controls::Target ? v.target : v.change;
            const bool status=b.key==Controls::Attack || b.key==Controls::Dodge;
            const float x=halfX-touchUI.inset-b.right, y=b.bottom-halfY;
            item.group=piece(v.rect,x,y,0,0);
            auto parent=item.group.rect;
            item.button=motif(parent,0,0,b.extent,b.extent,Inlay::Action);
            u.set(raycast,item.button.graphic,true);
            item.caption=piece(parent,0,status ? 7.f : b.key==Controls::Next ? 4.f : 0.f,
                               110,26,paper,b.caption,status ? 18 : 15);
            if (status) {
                item.status=piece(parent,0,-12,90,20,ivory,"Ready",13);
                item.line=piece(parent,0,-25,0,2,brass);
            } else if (b.key==Controls::Next) {
                for (auto &member:v.member) {
                    member=piece(parent,0,-12,5,5,grey);
                    u.set(angles,member.rect,Vec3{0,0,45});
                }
            }
        }
    }

    bool build(int w,int h,bool pad,bool touch,bool party) {
        v = {};
        v.w=w; v.h=h; v.touch=touch; v.pad=pad; v.party=party;
        scale = std::min(h/720.f,w/960.f);
        halfX = w/(2*scale); halfY = h/(2*scale);
        auto counters=u.call(find,nullptr,{waveViews});
        auto wave=Unity::read<uintptr_t>(counters,24) ? Unity::read<Object>(counters,32) : nullptr;
        auto value=Unity::read<Object>(wave,waveCount);
        if (value) v.face=u.call(readFace,value);
        v.gameFont=v.face!=nullptr;
        if (!v.face) v.face=u.call(builtin,nullptr,{u.type(kFont),u.string_new("Arial.ttf")});
        if (!v.face) { u.error("missing UI font","Arial"); return false; }
        v.root = object("Bunker Real-time Battles");
        if (!v.root || u.failed) return false;
        handle = u.gchandle_new(v.root,0);
        u.set(active,v.root,false);
        auto canvas = component(v.root,kCanvas);
        u.set(renderMode,canvas,0);
        u.set(order,canvas,200);
        v.rect = u.call(transform,v.root);
        v.lockOn=motif(v.rect,0,0,48,48,Inlay::Lock);
        show(v.lockOn,false);
        tag(v.lock,false);
        tag(v.self,true);
        v.alert=motif(v.self.group.rect,0,29,112,26,Inlay::Cue);
        v.cue=piece(v.alert.rect,0,0,112,26,soot,"DODGE",14);
        show(v.alert,false);
        // Below the game's own combo and damage panel at the right edge.
        v.combo=piece(v.rect,halfX-112,18,150,30,ivory,"2 HITS",19);
        show(v.combo,false);
        v.portrait=motif(v.rect,0,0,148,148,Inlay::Portrait);
        show(v.portrait,false);
        if (touch) touchStrip(w,h,party);
        else strip(pad,party);
        v.note=motif(v.strip.rect,0,-45,204,26,Inlay::Label);
        v.noteText=piece(v.note.rect,0,.5f,204,26,paper," ",14);
        show(v.note,false);
        if (!u.failed && u.report) u.report(v.gameFont ? "Real-time battles: wave HUD font" : "Real-time battles: default HUD font");
        return !u.failed;
    }
    void clearPortrait() {
        if (selected) u.gchandle_free(selected);
        selected=0;
    }

    void highlight(const Display &d) {
        auto tr=selected ? u.gchandle_get_target(selected) : nullptr;
        if (d.portrait!=v.selected || d.wave!=v.wave || (tr && !Unity::read<Object>(tr,16))) {
            clearPortrait();
            tr=nullptr;
            v.selected=d.portrait;
            v.wave=d.wave;
            auto items=u.call(find,nullptr,{presenters});
            auto count=Unity::read<uintptr_t>(items,24);
            for (size_t i=0;i<count && i<3;++i) {
                auto view=Unity::read<Object>(items,32+sizeof(Object)*i);
                if (!view || Unity::read<int>(view,presenterIndex)!=d.portrait) continue;
                tr=u.call(componentTr,view);
                if (tr) selected=u.gchandle_new(tr,0);
                break;
            }
        }
        // This is the same screen-space canvas as the original touch
        // buttons. Track its real position, including slide animations.
        Vec3 at=tr ? u.value<Vec3>(u.call(world,tr)) : Vec3{};
        float pixel=tr ? u.value<Vec3>(u.call(loss,tr)).x : 0;
        bool shown=tr && at.y>0 && at.y<v.h*.35f && pixel>0;
        show(v.portrait,shown);
        if (shown) {
            const float width=208.f*pixel/scale;
            resize(v.portrait,width,width);
            move(v.portrait,at.x/scale-halfX,at.y/scale-halfY);
        }
    }

    // The manager handles mute, duplicate sounds and disabled audio. A
    // missing class or clip leaves the battle silent, never switched off.
    void bindSounds() {
        v.soundsTried=true;
        Unity audio=u;
        audio.report=nullptr;
        auto manager=audio.klass("Dark.Audio","AudioManager");
        auto managers=audio.call(find,nullptr,{audio.type(manager)});
        if (audio.failed || !managers || !Unity::read<uintptr_t>(managers,24)) return;
        auto instance=Unity::read<Object>(managers,32);
        auto name=audio.method(audio.klass("UnityEngine","Object"),"get_name");
        auto all=audio.method(audio.klass("UnityEngine","Resources"),"FindObjectsOfTypeAll",1);
        auto clips=audio.call(all,nullptr,{audio.type(audio.klass("UnityEngine","AudioClip"))});
        v.playSound=audio.method(manager,"PlayOneShotSe",2);
        if (audio.failed || !instance || !clips) return;
        const auto count=Unity::read<uintptr_t>(clips,24);
        if (!count || count>8192) return;
        bool rung=false;
        for (uintptr_t i=0;i<count;++i) {
            auto clip=Unity::read<Object>(clips,32+i*sizeof(Object));
            if (!clip || !Unity::read<Object>(clip,16)) continue;
            auto label=audio.call(name,clip);
            if (audio.failed || !label) return;
            const int length=Unity::read<int>(label,16);
            auto chars=static_cast<char *>(label)+20;
            for (int b=0;b<Chimes;++b)
                if (!v.chime[b] && length==int(chimeClips[b].size()) &&
                    !std::memcmp(chars,chimeClips[b].data(),length*2)) {
                    v.chime[b]=u.gchandle_new(clip,0);
                    rung=true;
                }
        }
        if (!rung) return;
        v.audioManager=u.gchandle_new(instance,0);
        if (u.report) u.report("Real-time battles: battle sounds ready");
    }
    void sound(Chime which,float volume) {
        if (!v.audioManager || !v.chime[which]) return;
        auto manager=u.gchandle_get_target(v.audioManager);
        auto clip=u.gchandle_get_target(v.chime[which]);
        if (!manager || !clip || !Unity::read<Object>(manager,16) || !Unity::read<Object>(clip,16)) return;
        Unity audio=u;
        audio.report=nullptr;
        audio.call(v.playSound,manager,{clip,&volume});
    }
    void dropSounds() {
        for (auto &chime:v.chime) {
            if (chime) u.gchandle_free(chime);
            chime=0;
        }
        if (v.audioManager) u.gchandle_free(v.audioManager);
        v.audioManager=0;
    }
    void release() {
        clearPortrait();
        dropSounds();
        inlay.release(u,destroy);
        if (!handle) return;
        if (Unity::read<Object>(u.gchandle_get_target(handle),16)) {
            Object error = nullptr;
            u.runtime_invoke(destroy,nullptr,&v.root,&error);
        }
        u.gchandle_free(handle);
        handle = 0;
        visible = false;
        v = {};
    }
    void hide() {
        clearPortrait();
        v.selected = 0;
        if (handle && visible && Unity::read<Object>(u.gchandle_get_target(handle),16))
            u.set(active,v.root,false);
        visible = false;
    }
    struct Mark {
        bool valid = false;
        Point at{}, centre{};
        int side = 0;
    };
    Mark locate(Object camera,Object map,Id id,bool mine) {
        if (!camera || !map || !id) return {};
        auto actor = u.call(lookup,map,{&id});
        auto ctrl = actor ? u.call(controller,nullptr,{actor}) : nullptr;
        if (!ctrl || !Unity::read<Object>(ctrl,16)) return {};
        auto rig = u.call(accessor,ctrl);
        auto anchor = [&](Object bone, float fallback) {
            Object part = rig ? u.call(bone,rig) : nullptr;
            Vec3 p{};
            if (part && Unity::read<Object>(part,16)) p = u.value<Vec3>(u.call(world,part));
            else {
                p = u.value<Vec3>(u.call(actorPos,ctrl));
                p.y += fallback;
            }
            return u.value<Vec3>(u.call(project,camera,{&p}));
        };
        const auto p = anchor(head,mine ? 1.8f : 2.f);
        const auto mid = mine ? p : anchor(chest,1.1f);
        if (!std::isfinite(p.x) || !std::isfinite(p.y) || std::abs(p.z)<.001f) return {};
        const float edgeX = halfX-70, edgeY = halfY-120;
        auto point = [&](Vec3 pos) {
            return Point{(pos.x*2-1)*halfX,(pos.y*2-1)*halfY};
        };
        Point pos = point(p);
        if (!mine && mid.z>0 && std::isfinite(mid.x) && std::isfinite(mid.y)) {
            // The head can swing far past the torso on larger creatures.
            // Keep the name and the lock-on aperture on one vertical axis.
            const auto centre=point(mid);
            pos.x=centre.x;
            pos.y=std::clamp(pos.y,centre.y-2.f,centre.y+70.f);
        }
        if (p.z<0) pos.x = pos.x>0 ? -halfX : halfX;
        const int side = pos.x < -edgeX ? -1 : pos.x>edgeX ? 1 : 0;
        float y = side ? std::clamp(pos.y,-halfY*.48f,halfY*.48f)
                       : std::clamp(pos.y+(mine ? 53 : 43),-halfY*.48f,edgeY);
        return {true,{std::clamp(pos.x,-edgeX,edgeX),y},point(mid),side};
    }

    void marker(Tag &t,Mark m,int hp,bool mine) {
        show(t.group,m.valid);
        if (!m.valid) return;
        move(t.group,m.at.x,m.at.y);
        const float w=mine ? 48.f : 76.f;
        const float filled=w*std::clamp(hp,0,100)/100.f;
        resize(t.track,filled,2);
        move(t.track,(filled-w)*.5f,-12);
        show(t.pointer,mine || m.side);
        if (t.pointer.on) move(t.pointer,m.side ? m.side*(w/2+15) : 0,m.side ? 0 : -20);
    }

    void render(const Display &d,bool touch=false) {
        if (!prepared || u.failed) return;
        int w=u.value<int>(u.call(width)), h=u.value<int>(u.call(height));
        if (w<320 || h<180 || !d.player) { hide(); return; }
        if (handle && (w!=v.w || h!=v.h || touch!=v.touch || v.party!=d.canSwitch ||
            !Unity::read<Object>(u.gchandle_get_target(handle),16))) release();
        if (!handle && !build(w,h,d.pad,touch,d.canSwitch)) { release(); return; }
        if (!visible) { u.set(active,v.root,true); visible = true; }
        if (!v.soundsTried) bindSounds();
        v.quick.render(*this,d.bar,touch);
        if (!touch && d.pad!=v.pad) {
            v.pad=d.pad;
            write(v.move.key,d.pad ? "LS" : "WASD");
            write(v.attack.key,d.pad ? "X" : "J");
            write(v.dodge.key,d.pad ? "B" : "K");
            write(v.target.key,d.pad ? "R3" : "T");
            if (v.party) write(v.change.key,d.pad ? "LB / RB" : "Q / E");
        }
        highlight(d);
        auto camera = u.call(main), map = u.call(actorMap);
        Mark me = locate(camera,map,d.player,true), enemy = locate(camera,map,d.target,false);
        const bool cue = d.warning>=0 && d.warning<invulnerable && !d.guarded && !d.dodgeLeft;
        const bool warning=cue || d.evadeLeft || d.guarded || d.dashLeft || d.assist;
        // One sound when the dodge prompt lights up or a switch covers a fighter.
        const int cueKey=d.assist ? -1 : cue ? int(d.threat) : 0;
        if (cueKey && cueKey!=v.cueSound) sound(d.assist ? Slip : Warn,d.assist ? .55f : .4f);
        v.cueSound=cueKey;
        if (me.valid && enemy.valid && std::abs(me.at.x-enemy.at.x)<110 &&
            std::abs(me.at.y-enemy.at.y)<(warning ? 75.f : 50.f)) {
            float above=me.at.y+(warning ? 80.f : 60.f);
            enemy.at.y=above<halfY-79 ? above : me.at.y-60;
        }
        marker(v.self,me,d.health,true);
        show(v.note,note!=nullptr);
        if (note) write(v.noteText,note);
        show(v.alert,me.valid && warning);
        if (v.alert.on) {
            const bool success=d.evadeLeft || d.guarded || d.dashLeft || d.assist;
            paint(v.alert,success ? ivory : neutral);
            write(v.cue,d.assist ? "ASSIST" : d.evadeLeft ? "EVADED" : success ? "DODGING" :
                  d.threatKind==Strike::Heavy ? "HEAVY" : d.threatKind==Strike::Quick ? "QUICK" :
                  touch ? "DODGE" : d.pad ? "B   DODGE" : "K   DODGE");
        }
        marker(v.lock,enemy,d.targetHealth,false);
        write(v.lock.label,d.edge>0 ? "WEAK" : d.edge<0 ? "RESIST" : "TARGET");
        show(v.combo,d.combo>=2);
        if (v.combo.on) {
            static char hits[100][12];
            const int n=std::min(d.combo,99);
            if (!hits[n][0]) std::snprintf(hits[n],sizeof hits[n],"%d HITS",n);
            write(v.combo,hits[n]);
        }
        const auto centre = enemy.centre;
        const bool brackets = enemy.valid && !enemy.side && std::isfinite(centre.x) && std::isfinite(centre.y) &&
            std::abs(centre.x)<halfX-22 && centre.y<halfY-60 && centre.y>-halfY*.48f;
        show(v.lockOn,brackets);
        if (brackets) move(v.lockOn,centre.x,centre.y);
        if (d.canSwitch) {
            for (int i=0;i<3;++i) {
                auto &bar=v.member[i];
                show(bar,i<d.partySize);
                if (bar.on) {
                    const bool current=Roster::column(d.slot)==i;
                    float side=current ? 6.5f : 4.f;
                    resize(bar,side,side);
                    move(bar,(touch ? 0.f : 36.f)+15*(i-(d.partySize-1)*.5f),touch ? -12 : -9);
                    paint(bar,current ? paper :
                          (d.partyMask & (1u<<i)) ? Colour{.63f,.57f,.47f,1.f} : Colour{.32f,.29f,.24f,1.f});
                }
            }
        }
        const bool queued = d.buffered && !d.ready && !d.attacking;
        write(v.attack.status,d.attacking ? "Attacking" : queued ? "Queued" : d.ready ? "Ready" : "Cooldown");
        paint(v.attack.button,d.ready || (touched & Controls::Attack) ? neutral : grey);
        if (!touch) paint(v.attack.key,d.ready ? paper : grey);
        paint(v.attack.status,d.ready || queued ? ivory : grey);
        write(v.dodge.status,cue ? "Now" : d.dodgeLeft ? "Recovering" : "Ready");
        paint(v.dodge.button,d.dodgeLeft && !(touched & Controls::Dodge) ? grey : neutral);
        if (!touch) paint(v.dodge.key,d.dodgeLeft ? grey : paper);
        else {
            paint(v.target.button,touched & Controls::Target ? ivory : neutral);
            if (v.party) paint(v.change.button,touched & Controls::Next ? ivory : neutral);
        }
        paint(v.dodge.status,cue ? paper : d.dodgeLeft ? grey : ivory);
        show(v.dodge.line,d.dodgeLeft>0);
        if (d.dodgeLeft) {
            float amount = 58.f*(dodgeRecovery-d.dodgeLeft)/dodgeRecovery;
            resize(v.dodge.line,amount,1.5f);
            move(v.dodge.line,(touch ? 0.f : 21.f)+(amount-58)/2,touch ? -25 : -18.5f);
        }
        if (u.failed) release();
    }
};
} // namespace bunker::battle
