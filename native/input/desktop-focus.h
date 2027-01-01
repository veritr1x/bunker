// Native controller navigation of the game's own UI: a focus that the D-pad moves between the controls
// actually on screen, and A presses through the control's own handler (DarkButton.OnTap / OnLongTap,
// a Unity Selectable's OnPointerClick, a gesture detector's OnPointerDown/Up, the title's OnTapTitle).
// No touch is made. See docs/gamepad-movement.md.
// The input side (desktop-input.h) calls DesktopPadFocus once a frame on menu screens and shows its
// ring on the place this returns. Set REINCOMP_PAD_FOCUS_TRACE to log to pad-focus.log beside the player.
namespace desktop_focus {
using namespace desktop_skip;
using desktop_move::Handle;

// Tap: DarkButton. Click: Unity Selectable. Slide: Unity Slider. Gesture: a small EventSystemGestureDetector
// (the field's Yes/No answers and other tap areas). Screen: a tap-anywhere screen (the title), which A
// presses even when nothing has focus. Backdrop: a full-screen tap layer frontmost at the centre while no
// control is on screen ("Mama's News", story messages); A taps it, the D-pad does not stop on it.
enum Kind { Tap, Click, Slide, Gesture, Screen, Backdrop };
struct Item { P object; Kind kind; float x, y; };  // x, y: Unity pixels from the bottom left
static std::vector<Item> items;
static Handle focus;
static Kind focusKind;
static float focusAt[2];
static ULONGLONG scanAt, holdSince;
static bool holding, longTapped;
static int retryDirection;
static int waitingDirection;  // a move that waits: for A to be let go, or for the one before it
static ULONGLONG retryAt;

#ifndef PAD_FOCUS_LOG
#define PAD_FOCUS_LOG "pad-focus.log"
#endif
static FILE *trace(){
    static FILE *file=std::getenv("REINCOMP_PAD_FOCUS_TRACE")?std::fopen(PAD_FOCUS_LOG,"w"):nullptr;
    return file;
}
static std::string nameOf(P object){
    std::string out;
    P text=get(object,"get_name");
    if(!text)return out;
    const int length=*reinterpret_cast<int32_t *>(static_cast<char *>(text)+0x10);
    auto chars=reinterpret_cast<const uint16_t *>(static_cast<char *>(text)+0x14);
    for(int i=0;i<length && i<48;++i)out+=char(chars[i]<0x80?chars[i]:'?');
    return out;
}
static P all(const char *ns,const char *name){
    static auto find=reinterpret_cast<P(*)(P)>(registry.at("UnityEngine.Object::FindObjectsOfType"));
    P cls=type(ns,name);
    return cls?find(il2cpp_type_get_object(il2cpp_class_get_type(cls))):nullptr;
}
static int length(P array){return array?int(invoke("il2cpp_array_length",array)):0;}
static P at(P array,int i){
    P item=nullptr;
    std::memcpy(&item,static_cast<const char *>(array)+il2cpp_array_object_header_size()+size_t(i)*sizeof(P),sizeof item);
    return item;
}
static bool flag(P object,const char *getter){
    bool on=false;
    return value(get(object,getter),on) && on;
}
static void screenSize(int &w,int &h){
    static P screen=type("UnityEngine","Screen");
    P box=nullptr;
    w=h=0;
    if(call(screen,nullptr,"get_width",{},&box))value(box,w);
    if(call(screen,nullptr,"get_height",{},&box))value(box,h);
}
static void dumpItems();
static P componentOf(P gameObject,P typeObject);
static P frontAt(float x,float y);
// The field's own drag area: the full-screen gesture catcher the walk reads, named "detector".
static bool fieldDragArea(P detector){return nameOf(detector)=="detector";}
// The field's prompt (the mark over a door or a person) while it is hidden: it keeps taking raycasts
// under a question, faded out by its own AccessIconAction (_isVisible false). Gathered once a scan.
static std::vector<P> hiddenPrompts;
static void findHiddenPrompts(){
    hiddenPrompts.clear();
    P actions=all("Dark.View.HeadUpDisplay","AccessIconAction");
    for(int i=0,n=length(actions);i<n;++i){
        P action=at(actions,i);
        auto field=il2cpp_class_get_field_from_name(classOf(action),"_isVisible");
        uint8_t visible=1;
        if(field)invoke("il2cpp_field_get_value",action,field,&visible);
        if(!visible)hiddenPrompts.push_back(get(action,"get_transform"));
    }
}
// A faded-out icon: the graphic a raycast met is a picture (an Image with a sprite) whose colour has been
// faded to nothing, as HUD buttons are when the HUD hides. Invisible tap areas have no sprite.
static bool fadedIcon(P hit,P control){
    static P imageType=[]{P c=type("UnityEngine.UI","Image");return c?il2cpp_type_get_object(il2cpp_class_get_type(c)):nullptr;}();
    P image=componentOf(hit,imageType);
    float colour[4]{};
    if(!image || !value(get(image,"get_color"),colour) || colour[3]>=.05f || !get(image,"get_sprite"))return false;
    if(auto f=trace()){
        static std::string said;
        const std::string name=nameOf(control)+" ";
        if(said.find(name)==std::string::npos){said+=name;std::fprintf(f,"  %s left out: faded icon %s\n",nameOf(control).c_str(),nameOf(hit).c_str());std::fflush(f);}
    }
    return true;
}
static bool hiddenPrompt(P control){
    if(hiddenPrompts.empty())return false;
    P transform=get(control,"get_transform");
    for(P prompt:hiddenPrompts){
        bool inside=false;
        if(prompt && value(get(transform,"IsChildOf",{prompt}),inside) && inside)return true;
    }
    return false;
}
// Every control a finger could press now: live, on screen and frontmost where it stands. Testing one
// takes a raycast, and a raycast walks every graphic on its canvas: a screen with hundreds of controls
// (Recollections of Dusk's deck and loadout) takes a tenth of a second or more to test whole. So a look
// the player did not ask for is spread over frames, a few milliseconds each (scanSome), and the controls
// found replace items only once all are tested, and the next look waits nine times as long as this one
// spent, so looking takes at most a tenth of the time. A press uses what was found while nothing the
// focus did (a tap, a scroll) has changed the screen since that look began and it is under five seconds
// old, and the same objects are live (a screen opened by a mouse click or by the game is another set).
// Otherwise only what the press is about is looked at: the control that has the focus, and for a move the
// controls that way, the nearest first (seek). A with nothing focused tests all at once.
struct Candidate { P object; Kind kind; };
static unsigned changes;  // taps and scrolls made by the focus: each makes what a look found stale
static struct Scanning {
    bool active=false;
    unsigned changes=0;           // changes when this look began
    ULONGLONG startedAt=0;
    uint64_t objects=0;           // which objects this look gathered (gatherInto)
    uint64_t foundObjects=0;      // which objects the look that found items gathered
    bool done=false;              // items come from a finished look begun at startedAt, after changes
    // A look made since now was read has begun after it.
    bool fresh(ULONGLONG now) const {return done && changes==desktop_focus::changes && (now<startedAt || now-startedAt<5000);}
    std::vector<Candidate> candidates;
    size_t next=0;
    std::vector<Item> found;
    int casts=0;
    double spentMs=0;             // time this look has taken so far
} scanning;
// The objects of each kind that may be controls, into list when given, and a print of which they are.
// Only gathered here: which are live and the size of a control is asked as each is tested (testSome),
// within its budget.
static void gatherInto(std::vector<Candidate> &list,uint64_t &print){
    print=0;
    auto add=[&](P array,Kind kind){
        for(int i=0,n=length(array);i<n;++i){
            P object=at(array,i);
            print=print*1099511628211ull+(reinterpret_cast<uintptr_t>(object)^kind);
            list.push_back({object,kind});
        }
    };
    add(all("Dark.View.UserInterface.Parts","DarkButton"),Tap);
    add(all("Adam.Framework.FrontEnd.UserInterface","EventSystemGestureDetector"),Gesture);
    add(all("Dark.View.Title","TitleScreen"),Screen);
    add(all("UnityEngine.UI","Selectable"),Click);
}

static void gather(){
    auto &list=scanning.candidates;
    list.clear();
    scanning.found.clear();
    scanning.next=0;
    scanning.casts=0;
    scanning.spentMs=0;
    scanning.active=true;
    scanning.changes=changes;
    scanning.startedAt=GetTickCount64();
    findHiddenPrompts();
    gatherInto(list,scanning.objects);
}
// Whether a gathered object is a live control of its kind (a Selectable may turn out a Slider).
static bool live(Candidate &candidate,int w,int h){
    P object=candidate.object;
    switch(candidate.kind){
    case Tap: return flag(object,"get_IsActive");
    case Screen: return flag(object,"get_isActiveAndEnabled");
    case Gesture:{
        // Gesture detectors: only ones the size of a control. The field's drag area and other catchers
        // that cover much of the screen are not things to point at.
        float rect[4];
        P transform=get(object,"get_transform");
        P scale=transform?get(transform,"get_lossyScale"):nullptr;
        float s[3]={1,1,1};
        if(!value(get(transform,"get_rect"),rect))return false;
        if(scale)value(scale,s);
        // Rough size in screen pixels: the canvas scale is in lossyScale for overlay canvases.
        const float area=std::fabs(rect[2]*s[0]*rect[3]*s[1]);
        if(area>.45f*w*h || area<1){
            if(auto f=trace())if(flag(object,"get_isActiveAndEnabled") && area>=1){
                static std::string skipped;
                const std::string name=nameOf(object);
                if(skipped.find(name)==std::string::npos){skipped+=name+" ";std::fprintf(f,"detector %s left out: %.0f%% of the screen\n",name.c_str(),100*area/(w*h));std::fflush(f);}
            }
            return false;
        }
        return true;
    }
    default:{
        if(!flag(object,"IsInteractable"))return false;
        static P sliderClass=type("UnityEngine.UI","Slider");
        if(sliderClass && il2cpp_class_is_subclass_of(classOf(object),sliderClass,false))candidate.kind=Slide;
        return true;
    }
    }
}
// Whether a finger could press a candidate now, and where.
static bool pressable(HitTest &test,Candidate &candidate,int w,int h,Item &out){
    if(!live(candidate,w,h))return false;
    if(candidate.kind==Screen){  // "Tap to start" stands low in the middle
        out={candidate.object,Screen,w*.5f,h*.15f};
        return true;
    }
    float position[2];
    if(!test.hits(candidate.object,position,w,h) || hiddenPrompt(candidate.object) || fadedIcon(test.lastHit,candidate.object))return false;
    out={candidate.object,candidate.kind,position[0],position[1]};
    return true;
}
// Test candidates until budgetMs has passed (at least one). True once all are tested.
static bool testSome(int w,int h,double budgetMs){
    HitTest test;
    if(!test.init()){scanning.active=false;return false;}
    // steady_clock: every player builds this (Windows, Linux, Android, iOS).
    const auto begin=std::chrono::steady_clock::now();
    const auto elapsedMs=[&]{return std::chrono::duration<double,std::milli>(std::chrono::steady_clock::now()-begin).count();};
    auto &found=scanning.found;
    while(scanning.next<scanning.candidates.size()){
        Candidate candidate=scanning.candidates[scanning.next++];
        Item item;
        if(pressable(test,candidate,w,h,item)){
            bool twice=false;  // one control, two parts
            if(item.kind!=Screen)for(auto &other:found)twice|=std::fabs(other.x-item.x)<4 && std::fabs(other.y-item.y)<4;
            if(!twice)found.push_back(item);
        }
        if(elapsedMs()>=budgetMs)break;
    }
    scanning.casts+=test.casts;
    scanning.spentMs+=elapsedMs();
    return scanning.next>=scanning.candidates.size();
}
static int indexOf(P object){
    for(size_t i=0;i<items.size();++i)if(items[i].object==object)return int(i);
    return -1;
}
// What was just seen of one control, kept among the items. Returns its index.
static int keep(const Item &item){
    int index=indexOf(item.object);
    if(index<0){index=int(items.size());items.push_back(item);}
    else items[size_t(index)]=item;
    return index;
}
// The control that has the focus, looked at by itself: kept where it stands now, or the focus is gone.
static bool lookAtFocus(int w,int h){
    Candidate candidate{focus.target(),focusKind};
    HitTest test;
    Item item;
    if(!candidate.object || candidate.kind==Backdrop || !test.init())return candidate.object!=nullptr;
    if(!pressable(test,candidate,w,h,item))return false;
    keep(item);
    return true;
}
static void finish(int w,int h){
    scanning.active=false;
    scanning.done=true;
    scanning.foundObjects=scanning.objects;
    items=std::move(scanning.found);
    scanning.found.clear();
    // A look spread over seconds may have tested the focused control before it was there, or before its list moved.
    lookAtFocus(w,h);
    // No control on screen: a full-screen tap layer frontmost at the centre takes A, as a tap anywhere
    // would. Not the field's own drag area, which a tap would only turn into a step.
    bool controls=false;
    for(auto &item:items)controls|=item.kind!=Screen;
    if(!controls && w>0){
        static P detectorType=[]{P c=type("Adam.Framework.FrontEnd.UserInterface","EventSystemGestureDetector");
                                 return c?il2cpp_type_get_object(il2cpp_class_get_type(c)):nullptr;}();
        P hit=frontAt(w*.5f,h*.5f);
        P detector=hit && detectorType?componentOf(hit,detectorType):nullptr;
        if(detector && flag(detector,"get_isActiveAndEnabled") && !fieldDragArea(detector))
            items.push_back({detector,Backdrop,w*.5f,h*.5f});
    }
    if(auto f=trace()){std::fprintf(f,"scan: %zu candidates, %d raycasts, %zu kept, %.0f ms\n",scanning.candidates.size(),scanning.casts,items.size(),scanning.spentMs);std::fflush(f);}
    dumpItems();
}
static void scan(){
    int w=0,h=0;
    screenSize(w,h);
    if(!w || !h)return;
    gather();
    if(testSome(w,h,1e9))finish(w,h);
    else {items.clear();scanning.done=false;}
}
// Part of a look: true once it is done and items is current.
static bool scanSome(double budgetMs){
    int w=0,h=0;
    screenSize(w,h);
    if(!w || !h)return false;
    if(!scanning.active)gather();
    if(!testSome(w,h,budgetMs))return false;
    finish(w,h);
    return true;
}
// With the trace on: the controls found, whenever the set changes; and gesture detectors left out.
static void dumpItems(){
    auto f=trace();
    if(!f)return;
    static std::string last;
    std::string now;
    char line[128];
    for(auto &item:items){
        std::snprintf(line,sizeof line," %s/%d@%.0f,%.0f",nameOf(item.object).c_str(),int(item.kind),item.x,item.y);
        now+=line;
    }
    if(now==last)return;
    last=now;
    std::fprintf(f,"controls:%s\n",now.c_str());
    std::fflush(f);
}
// How near a control is for a move: 1 up, 2 down, 3 left, 4 right, and 0 any way. Negative: not that way.
static float reach(float dx,float dy,int direction){
    if(!direction)return std::hypot(dx,dy);
    const float along=direction==1?dy:direction==2?-dy:direction==3?-dx:dx;
    const float across=std::fabs(direction<=2?dx:dy);
    if(along<8)return -1;
    // Nearest by distance, with the sideways part counted double. Controls within 45 degrees of the
    // direction come first: otherwise a header button a little to the left but far above wins "left"
    // over the next control on the same row. Outside that cone only when there is none in it (the
    // battle menu's Quit, below and between its two upper buttons).
    return along*along+4*across*across+(across>along?1e12f:0.f);
}
// The nearest control that way, favouring ones in line.
static int nearest(float x,float y,int direction){
    int best=-1;
    float bestScore=1e30f;
    for(size_t i=0;i<items.size();++i){
        const float score=items[i].kind==Backdrop?-1:reach(items[i].x-x,items[i].y-y,direction);
        if(score>=0 && score<bestScore){bestScore=score;best=int(i);}
    }
    return best;
}
// The control a whole look would give for a move, without one. First every candidate's place is asked, then they
// are tested (a raycast each) from the nearest on, so the first a finger could press is the one. That is a handful
// of raycasts in place of hundreds, a few milliseconds each frame (step) until it is answered.
static struct Seek {
    bool active=false;
    int direction=0;
    bool retried=false;       // the move after a scroll
    bool answered=false, found=false;
    Item item{};              // where the move goes, when found
    struct Way { Candidate candidate; float x,y,reach; size_t order; };
    std::vector<Candidate> list;
    std::vector<Way> ways;
    size_t placed=0, tested=0;
    float x=0, y=0;
    bool any=false;           // nothing has the focus: the control nearest the ring, any way
    int casts=0, frames=0;
    double spentMs=0;
    void begin(int way,bool again,std::vector<Candidate> &&controls) {
        *this={};
        active=true;direction=way;retried=again;
        list=std::move(controls);
        findHiddenPrompts();
    }
    // from: the focused control, or the ring when nothing has the focus. Pixels.
    void step(const Item *focused,float ringX,float ringY,int w,int h,double budgetMs) {
        const auto begun=std::chrono::steady_clock::now();
        const auto elapsedMs=[&]{return std::chrono::duration<double,std::milli>(std::chrono::steady_clock::now()-begun).count();};
        HitTest test;
        if(!frames++){any=!focused;x=focused?focused->x:ringX;y=focused?focused->y:ringY;}
        if(test.init())while(!answered && elapsedMs()<budgetMs){
            if(placed<list.size()){
                Candidate &candidate=list[placed++];
                float position[2]={w*.5f,h*.15f};
                if(candidate.kind!=Screen && !HitTest::place(candidate.object,position,w,h))continue;
                const float distance=reach(position[0]-x,position[1]-y,any?0:direction);
                if(distance>=0)ways.push_back({candidate,position[0],position[1],distance,placed});
                continue;
            }
            if(!tested)std::stable_sort(ways.begin(),ways.end(),[](const Way &a,const Way &b){return a.reach<b.reach;});
            if(tested>=ways.size()){answered=true;break;}
            Way &way=ways[tested++];
            if(!pressable(test,way.candidate,w,h,item))continue;
            // One control, two parts: the part a whole look meets first.
            size_t order=way.order;
            Item part;
            for(auto &other:ways)
                if(other.order<order && std::fabs(other.x-way.x)<4 && std::fabs(other.y-way.y)<4 && pressable(test,other.candidate,w,h,part)){
                    item=part;
                    order=other.order;
                }
            answered=found=true;
        }
        casts+=test.casts;
        spentMs+=elapsedMs();
        if(answered)if(auto f=trace()){
            std::fprintf(f,"seek %d: %s, %zu of %zu that way, %d raycasts, %.0f ms in %d frames\n",direction,found?nameOf(item.object).c_str():"none",
                         ways.size(),list.size(),casts,spentMs,frames);
            std::fflush(f);
        }
    }
} seek;
// No control has the focus any more; why, for the log.
static void dropFocus(const char *why){
    if(auto f=focus.target()?trace():nullptr){std::fprintf(f,"no focus: %s%s\n",why,holding?", in the middle of a press":"");std::fflush(f);}
    focus.set(nullptr,true);
}
static void setFocus(const Item &item){
    focus.set(item.object,true);
    focusKind=item.kind;
    focusAt[0]=item.x;focusAt[1]=item.y;
    if(auto f=trace()){std::fprintf(f,"focus %s at %.0f,%.0f (%zu controls)\n",nameOf(item.object).c_str(),item.x,item.y,items.size());std::fflush(f);}
}
// A switch can be two controls in one place, ON and OFF (Bunker's battle mods): a press hides the one that has the
// focus and shows the other under the same parent. The focus goes on to that one, or the next A would be the dialog's.
static bool focusHidden(){return focus.target() && !flag(focus.target(),"get_isActiveAndEnabled");}
static bool takesOver(P object,float x,float y){
    if(object==focus.target() || std::fabs(x-focusAt[0])>=4 || std::fabs(y-focusAt[1])>=4)return false;
    const auto parent=[](P control){P transform=get(control,"get_transform");return transform?get(transform,"get_parent"):nullptr;};
    P shared=parent(focus.target());
    return shared && parent(object)==shared;
}
static bool handOver(std::vector<Candidate> &controls,int w,int h){
    HitTest test;
    if(!focusHidden() || !test.init())return false;
    for(auto &candidate:controls){
        float position[2];
        Item item;
        if(candidate.kind==Screen || !HitTest::place(candidate.object,position,w,h) || !takesOver(candidate.object,position[0],position[1]) ||
           !pressable(test,candidate,w,h,item))continue;
        keep(item);
        setFocus(item);
        return true;
    }
    return false;
}
#if defined(__ANDROID__) && defined(REINCOMP_PAD_PROBE)
#include <sys/system_properties.h>
// Test builds: debug.reincomp.pid sets the pointer id a Gesture press uses.
static bool probePointerId(int &id){
    char text[PROP_VALUE_MAX]{};
    return __system_property_get("debug.reincomp.pid",text)>0 && std::sscanf(text,"%d",&id)==1;
}
#else
static bool probePointerId(int &){return false;}
#endif
// The pointer id a press uses. The Windows player's gestures take the mouse's -1 (a new PointerEventData's);
// the phones' (and the Linux player's, which reports touch support) answer only touch ids: there A did
// nothing on Missions' Close, its tabs or Receive until the press used finger 0 (BlueStacks, 2026-12-19).
static bool pressPointerId(int &id){
    if(probePointerId(id))return true;
#if defined(_WIN32) && !defined(PAD_RESOLVER_BUILD)
    return false;
#else
    id=0;
    return true;
#endif
}
static bool press(const Item &item,const char *how){
    P object=item.object;
    float pos[2]={item.x,item.y};
    bool ok=false;
    if(item.kind==Tap){
        ok=call(classOf(object),object,how,{pos});
    }else if(item.kind==Screen){
        ok=!std::strcmp(how,"OnTap") && call(classOf(object),object,"OnTapTitle",{});
    }else if(item.kind==Gesture || item.kind==Backdrop){
        HitTest test;
        const char *event=!std::strcmp(how,"down")?"OnPointerDown":!std::strcmp(how,"OnTap")?"OnPointerUp":nullptr;
        if(event && test.init()){
            call(classOf(test.pointer),test.pointer,"set_position",{pos});
            if(int id=0; pressPointerId(id))call(classOf(test.pointer),test.pointer,"set_pointerId",{&id});
            ok=call(classOf(object),object,event,{test.pointer});
        }
    }else if(!std::strcmp(how,"OnTap")){
        HitTest test;
        if(test.init()){
            int left=0;
            call(classOf(test.pointer),test.pointer,"set_position",{pos});
            call(classOf(test.pointer),test.pointer,"set_button",{&left});
            if(int id=0; pressPointerId(id))call(classOf(test.pointer),test.pointer,"set_pointerId",{&id});
            ok=call(classOf(object),object,"OnPointerClick",{test.pointer});
        }
    }
    if(auto f=trace()){std::fprintf(f,"%s %s -> %d\n",how,nameOf(object).c_str(),int(ok));std::fflush(f);}
    return ok;
}
static void slide(P slider,int step){
    float v=0,lo=0,hi=1;
    value(get(slider,"get_value"),v);value(get(slider,"get_minValue"),lo);value(get(slider,"get_maxValue"),hi);
    // Whole steps where the range is a small count (the game's 0-10 volumes are float sliders shown
    // as whole numbers); twentieths of a fraction range.
    const float range=hi-lo;
    const float delta=flag(slider,"get_wholeNumbers") || (range>=2 && range<=40)?1.f:range/20.f;
    float next=std::clamp(v+step*delta,lo,hi);
    call(classOf(slider),slider,"set_value",{&next});
}
// A game object's first component of a type. GameObject.GetComponent(Type) shares its name and argument
// count with GetComponent(String), which a lookup by name and count can pick instead: use GetComponents.
static P componentOf(P gameObject,P typeObject){
    P found=gameObject && typeObject?get(gameObject,"GetComponents",{typeObject}):nullptr;
    return length(found)?at(found,0):nullptr;
}
// The scroll view a control sits in (Unity's ScrollRect or the game's DarkScrollRect), or null.
static P scrollerOf(P control){
    static P types[2]={};
    static bool ready=false;
    if(!ready){
        P a=type("UnityEngine.UI","ScrollRect"),b=type("Dark.View.UserInterface.ScrollView","DarkScrollRect");
        types[0]=a?il2cpp_type_get_object(il2cpp_class_get_type(a)):nullptr;
        types[1]=b?il2cpp_type_get_object(il2cpp_class_get_type(b)):nullptr;
        ready=true;
    }
    // Walk up by hand: GetComponentInParent did not find the game's DarkScrollRect.
    P node=control?get(control,"get_transform"):nullptr;
    for(int depth=0;node && depth<12;++depth,node=get(node,"get_parent")){
        P object=get(node,"get_gameObject");
        for(P t:types){
            P scroller=t && object?componentOf(object,t):nullptr;
            if(scroller && flag(scroller,"get_isActiveAndEnabled"))return scroller;
        }
    }
    return nullptr;
}
// Whether a scroll view moves along an axis (0 across, 1 up and down) at all. The game's own takes a position
// for an axis it does not move on and then drops it, so asking it to move does not tell.
static bool scrollsAlong(P scroller,int axis){
    static P dark=type("Dark.View.UserInterface.ScrollView","DarkScrollRect");
    if(classOf(scroller)!=dark)return flag(scroller,axis?"get_vertical":"get_horizontal");
    auto field=il2cpp_class_get_field_from_name(dark,axis?"_isVerticalScroll":"_isHorizontalScroll");
    bool on=true;
    if(field)invoke("il2cpp_field_get_value",scroller,field,&on);
    return on;
}
// Scroll a scroll view by about four fifths of its view, natively (normalizedPosition: 0 left/bottom,
// 1 right/top). False when it is already at that end or cannot scroll that way.
static bool scrollBy(P scroller,int direction){
    float pos[2]{};
    if(!value(get(scroller,"get_normalizedPosition"),pos))return false;
    const int axis=direction<=2?1:0;
    if(!scrollsAlong(scroller,axis))return false;
    float step=.25f;
    P content=get(scroller,"get_content");
    P view=get(scroller,"get_viewport");
    if(!view)view=get(scroller,"get_transform");
    float c[4]{},v[4]{};
    if(content && view && value(get(content,"get_rect"),c) && value(get(view,"get_rect"),v)){
        const float extra=c[2+axis]-v[2+axis];
        if(extra<=1)return false;
        step=std::min(1.f,.8f*v[2+axis]/extra);
    }
    float sign=axis?(direction==2?-1.f:1.f):(direction==4?1.f:-1.f);
    // The game's DarkScrollRect counts down from the top: 0 is the top of the list.
    static P dark=type("Dark.View.UserInterface.ScrollView","DarkScrollRect");
    if(axis && classOf(scroller)==dark)sign=-sign;
    if(auto f=trace()){std::fprintf(f,"  list at %.3f,%.3f step %.2f sign %.0f\n",pos[0],pos[1],step,sign);std::fflush(f);}
    float next[2]={pos[0],pos[1]};
    next[axis]=std::clamp(pos[axis]+sign*step,0.f,1.f);
    if(std::fabs(next[axis]-pos[axis])<1e-3f)return false;
    call(classOf(scroller),scroller,"set_normalizedPosition",{next});
    if(auto f=trace()){std::fprintf(f,"scroll %s %d: %.2f -> %.2f\n",il2cpp_class_get_name(classOf(scroller)),direction,pos[axis],next[axis]);std::fflush(f);}
    return true;
}
// The frontmost UI object at a point (Unity pixels from the bottom left), or null.
static P frontAt(float x,float y){
    HitTest test;
    if(!test.init())return nullptr;
    float pos[2]={x,y};
    int count=0,index=0;
    P hit=nullptr;
    if(!call(classOf(test.pointer),test.pointer,"set_position",{pos}) ||
       !call(classOf(test.system),test.system,"RaycastAll",{test.pointer,test.results}) ||
       !value(get(test.results,"get_Count"),count) || !count || !value(get(test.results,"get_Item",{&index}),hit))return nullptr;
    return hit;
}
// On the field the D-pad walks; it moves the focus only while something lies over the field: the Mom
// menu, a question, a dialog (anything frontmost at the centre of the screen other than the field's own
// drag area), or while nothing walks (the title, a loading scene).
static bool fieldPaused(){
    // Asked every frame on the field: look again at most every 100 ms (each look makes a pointer event).
    static ULONGLONG lookAt=0;
    static bool cached=false;
    const auto tick=GetTickCount64();
    if(tick<lookAt)return cached;
    lookAt=tick+100;
    P controller=desktop_move::current();
    bool paused=!controller || flag(controller,"IsPause");
    std::string front;
    if(!paused){
        // Free when the field's own drag area (a gesture catcher covering most of the screen) is frontmost
        // at most of five points; a menu or a question covers it.
        int w=0,h=0;
        screenSize(w,h);
        static P detectorType=[]{P c=type("Adam.Framework.FrontEnd.UserInterface","EventSystemGestureDetector");
                                 return c?il2cpp_type_get_object(il2cpp_class_get_type(c)):nullptr;}();
        static constexpr float points[5][2]={{.5f,.5f},{.3f,.3f},{.7f,.3f},{.3f,.7f},{.7f,.7f}};
        int free=0;
        for(auto &point:points){
            P hit=w?frontAt(w*point[0],h*point[1]):nullptr;
            P detector=hit && detectorType?componentOf(hit,detectorType):nullptr;
            float rect[4]{};
            bool big=false;
            if(detector && value(get(get(detector,"get_transform"),"get_rect"),rect)){
                float scale[3]={1,1,1};
                value(get(get(detector,"get_transform"),"get_lossyScale"),scale);
                big=std::fabs(rect[2]*scale[0]*rect[3]*scale[1])>.5f*w*h;
            }
            // The walk takes touches that no UI catches. Another full-screen catcher (a tap-to-continue
            // layer such as "Mama's News") covers the field.
            big=big && fieldDragArea(detector);
            free+=big || !hit;
            front+=(front.empty()?"":",")+(hit?nameOf(hit):std::string("-"))+(big?"*":"");
        }
        paused=free<3;
        // A question on the field ("Enter story?", "Begin battle?") covers only a strip at the bottom.
        P choices=paused?nullptr:all("Dark.Variable.HeadUpDisplay.Choices","VariableChoicesParameter");
        // Asked only while it stands waiting for an answer (VariableChoicesState: StateType Idle, 3), as
        // Bunker's confirm checks: the object stays live after it is answered.
        static P stateType=[]{P c=type("Dark.Variable.HeadUpDisplay.Choices","VariableChoicesState");
                              return c?il2cpp_type_get_object(il2cpp_class_get_type(c)):nullptr;}();
        for(int i=0,n=length(choices);i<n && !paused;++i){
            P choice=at(choices,i);
            if(!flag(choice,"get_isActiveAndEnabled"))continue;
            P state=componentOf(get(choice,"get_gameObject"),stateType),data=nullptr;
            auto dataField=state?il2cpp_class_get_field_from_name(classOf(state),"_data"):nullptr;
            if(dataField)invoke("il2cpp_field_get_value",state,dataField,&data);
            auto kindField=data?il2cpp_class_get_field_from_name(classOf(data),"StateType"):nullptr;
            int kind=-1;
            if(kindField)invoke("il2cpp_field_get_value",data,kindField,&kind);
            if(kind==3){paused=true;front+=" +question";}
        }
    }
    static std::string last="?";
    const std::string now=std::to_string(int(controller!=nullptr))+std::to_string(int(paused))+front;
    if(now!=last)if(auto f=trace()){std::fprintf(f,"field controller=%d overlay=%d front=%s\n",int(controller!=nullptr),int(paused),front.c_str());std::fflush(f);}
    last=now;
    cached=paused;
    return paused;
}
}  // namespace desktop_focus

// Once a frame on menu screens. direction: 0 none, else 1 up, 2 down, 3 left, 4 right (one per press or
// repeat). confirm: A is held. from: where to start when nothing has focus yet (the ring, shares of the
// screen from the bottom left). out: the focused control (shares from the bottom left).
// Returns 1 while a control has focus, plus 2 when this call used A (the input side then makes no tap).
// A battle takes the D-pad itself; it goes to the focus only while a menu or a dialog has stopped the
// battle (Time.timeScale at 0: the battle menu, the quit question).
static bool battlePaused(){
    using namespace desktop_focus;
    static ULONGLONG lookAt=0;
    static bool cached=false;
    const auto tick=GetTickCount64();
    if(tick<lookAt)return cached;
    lookAt=tick+100;
    // Dialogs (the battle menu, its settings, the quit question) are listed by the dialog managers.
    const int open=desktop_skip::openDialogs();
    static P time=type("UnityEngine","Time");
    P box=nullptr;
    float scale=1;
    if(time && call(time,nullptr,"get_timeScale",{},&box))value(box,scale);
    const bool paused=open>0 || scale<.01f;
    if(paused!=cached)if(auto f=trace()){std::fprintf(f,"battle paused=%d (dialogs %d, timeScale %.2f)\n",int(paused),open,scale);std::fflush(f);}
    cached=paused;
    return paused;
}
// confirm: 1 A held, 2 B pressed this frame, 4 the ring or the mouse is used instead (the focus is let go). Returns 1 while a control has focus, 2 when A was used,
// 4 when B was used (the page's back arrow), 8 while a move waits for a look (desktop-focus: scanning).
// field: 1 the field screen, where focus waits for fieldPaused(); 2 a battle, where it waits for
// battlePaused().
PAD_EXPORT int DesktopPadFocus(int direction,int confirm,int field,const float *from,float *out){
    using namespace desktop_focus;
    const bool back=(confirm&2)!=0;  // B, on the frame it went down
    if((confirm&4) || (field && !(field==2?battlePaused():fieldPaused()))){
        dropFocus(confirm&4?"let go":"the game goes on");
        holding=false;retryDirection=0;waitingDirection=0;seek.active=false;
        return 0;
    }
    confirm&=1;
    const auto now=GetTickCount64();
    int w=0,h=0;
    screenSize(w,h);
    if(!w || !h)return 0;
    const auto rest=[]{return GetTickCount64()+std::max<ULONGLONG>(250,ULONGLONG(9*scanning.spentMs));};
    // A move made while A is held comes once it is let go: a thumb that rolls from one to the other would
    // otherwise lose it, and press the same control again. The move after a scroll comes once the list has moved.
    bool retried=false;
    if(direction){
        if(holding || seek.active){waitingDirection=direction;direction=0;}
    }else if(!holding && !seek.active){
        if(waitingDirection){direction=waitingDirection;waitingDirection=0;}
        else if(retryDirection && now>=retryAt){direction=retryDirection;retryDirection=0;retried=true;}
    }
    // A counts only as it goes down: holding it is no new question.
    const bool pressed=direction || (confirm && !holding);
    uint64_t objects=0;
    std::vector<Candidate> controls;
    if(pressed)gatherInto(controls,objects);
    const bool current=pressed && scanning.fresh(now) && objects==scanning.foundObjects;
    if(pressed && !current){
        scanning.done=false;  // stale: no press uses it again
        if(scanning.active && scanning.objects!=objects)scanning.active=false;  // begun on what is gone
        if(focus.target() && !lookAtFocus(w,h) && !handOver(controls,w,h))dropFocus("it cannot be pressed");
    }
    const auto focusedItem=[]()->const Item *{
        const int at=focus.target()?indexOf(focus.target()):-1;
        return at<0?nullptr:&items[size_t(at)];
    };
    const auto sliding=[&]{const Item *at=focusedItem();return at && at->kind==Slide && direction>=3;};
    // Listing the controls is enough for one frame: the search of them starts in the next one.
    const bool listed=direction && !current && !sliding();
    if(listed){seek.begin(direction,retried,std::move(controls));direction=0;}
    Item way{};
    bool sought=false,found=false;  // where the move goes was sought: to way, or nowhere
    if(seek.active){
        // A is for where the move before it goes, so that is settled first.
        seek.step(focusedItem(),from[0]*w,from[1]*h,w,h,confirm?1e9:listed?0:12);
        if(seek.answered){
            direction=seek.direction;retried=seek.retried;
            way=seek.item;sought=true;found=seek.found;
            seek.active=false;
        }
    }else if(scanning.active || now>=scanAt){
        if(scanSome(1.5))scanAt=rest();
    }
    if(confirm && !holding && !current && !found && !focus.target()){
        scan();
        scanAt=rest();
    }
    // B on a page: its header's back arrow, where a finger would go back. Some pages (the Menu screen)
    // ignore the Android back key that Bunker sends. Dialogs cover the arrow and keep Bunker's back.
    if(back)for(auto &item:items)
        if(item.kind!=Slide && nameOf(item.object)=="back_button"){
            press(item,"OnTap");
            focus.set(nullptr,true);holding=false;retryDirection=0;
            ++changes;
            return 4;
        }
    P focused=focus.target();
    int index=focused?indexOf(focused):-1;
    if(index<0 && focused && !holding && focusHidden())for(size_t i=0;i<items.size();++i)if(takesOver(items[i].object,items[i].x,items[i].y)){
        setFocus(items[i]);
        index=int(i);
        break;
    }
    if(index<0 && focused){dropFocus("it is not among the controls");holding=false;}
    if(index>=0){focusAt[0]=items[size_t(index)].x;focusAt[1]=items[size_t(index)].y;}
    int used=0;
    if(direction && !holding){
        if(index>=0 && items[size_t(index)].kind==Slide && direction>=3){
            slide(items[size_t(index)].object,direction==3?-1:1);
        }else{
            const float x=index>=0?focusAt[0]:from[0]*w,y=index>=0?focusAt[1]:from[1]*h;
            int next=sought?(found?keep(way):-1):index<0?-1:nearest(x,y,direction);
            if(!sought && index<0){  // the first press picks the control nearest the ring
                float best=1e30f;
                for(size_t i=0;i<items.size();++i){
                    const float d=std::hypot(items[i].x-x,items[i].y-y);
                    if(d<best){best=d;next=int(i);}
                }
            }
            // A move with no control beyond scrolls what is under the focus that way, then looks again.
            // Inside a list, the next control outside it waits until the list has scrolled to its end.
            P list=index>=0 && next>=0?scrollerOf(items[size_t(index)].object):nullptr;
            if(list && scrollerOf(items[size_t(next)].object)!=list){
                if(retried)next=-2;  // looked again after a scroll: stay in the list
                else if(scrollBy(list,direction)){retryDirection=direction;retryAt=now+180;next=-2;++changes;}
            }
            if(next>=0){setFocus(items[size_t(next)]);index=next;}
            else if(next==-2){}
            else if(index>=0 && !retryDirection){
                // Nothing further that way: scroll the focused control's own list, natively, and look again.
                P scroller=scrollerOf(items[size_t(index)].object);
                const bool moved=scroller && scrollBy(scroller,direction);
                if(moved){retryDirection=direction;retryAt=now+180;++changes;}
                if(auto f=trace()){std::fprintf(f,"edge %d: %s\n",direction,moved?"scrolled":scroller?"list at its end":"no list");std::fflush(f);}
            }
        }
    }
    // A with nothing focused presses a tap-anywhere screen when there is one.
    int target=index;
    if(target<0)for(size_t i=0;i<items.size();++i)if(items[i].kind==Screen || items[i].kind==Backdrop){target=int(i);break;}
    if(target>=0){
        const Item item=items[size_t(target)];
        if(confirm && !holding){
            holding=true;longTapped=false;holdSince=now;used=2;
            if(item.kind==Gesture || item.kind==Backdrop)press(item,"down");
        }
        else if(confirm && holding){
            used=2;
            if(!longTapped && item.kind==Tap && now-holdSince>=500){press(item,"OnLongTap");longTapped=true;}
        }else if(!confirm && holding){
            holding=false;used=2;
            if(longTapped)press(item,"OnEndLongTap");
            else if(item.kind!=Slide)press(item,"OnTap");
            scanAt=0;
            ++changes;
        }
    }else if(holding && !confirm)holding=false;
    // 8: a move waits for the controls to be known; ask again (on menu screens the router asks only while
    // the answer is not 0).
    const int busy=waitingDirection || seek.active?8:0;
    if(index<0)return (used?2:0)|busy;
    out[0]=focusAt[0]/w;out[1]=focusAt[1]/h;
    return 1|used|busy;
}
