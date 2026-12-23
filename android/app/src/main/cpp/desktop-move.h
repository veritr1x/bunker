// The controller's movement stick, given straight to the field's movement controller
// (Dark.Animation.ActorControllerWithGesturePan) as the pan a finger would make, without a touch.
// See docs/gamepad-movement.md. REINCOMP_PAD_MOVE_TRACE=1 enables movement-probe.log.
namespace desktop_move {
using namespace desktop_skip;
struct Handle {
    uint32_t id=0;
    P target() const {return id?reinterpret_cast<P>(invoke("il2cpp_gchandle_get_target",id)):nullptr;}
    void set(P object,bool weak){
        if(id)invoke("il2cpp_gchandle_free",id);
        id=object?static_cast<uint32_t>(weak?invoke("il2cpp_gchandle_new_weakref",object,false):invoke("il2cpp_gchandle_new",object,false)):0;
    }
};
static Handle controller, detector, autoRun, panData;
static bool panning, panBattle;
static float lastDir[2];
static int lastLevel=-1, frames;
static ULONGLONG nextFind;
static FILE *probeLog(){
    static FILE *file=[]() -> FILE * {
        const char *v=std::getenv("REINCOMP_PAD_MOVE_TRACE");
        return v && !std::strcmp(v,"1") ? std::fopen("movement-probe.log","w") : nullptr;
    }();
    return file;
}
// Match the Controller page: defaults apply to missing settings and the last valid choice wins.
static std::atomic<int> configured{1};
static void configure(std::string_view text){
    auto trim=[](std::string_view s){
        const auto first=s.find_first_not_of(" \t");
        return first==s.npos ? std::string_view{} : s.substr(first,s.find_last_not_of(" \t")-first+1);
    };
    bool on=true;
    while(!text.empty()){
        const auto end=text.find_first_of("\r\n");
        const auto line=text.substr(0,end);
        const auto eq=line.find('=');
        if(eq!=line.npos && trim(line.substr(0,eq))=="native_movement"){
            const auto value=trim(line.substr(eq+1));
            if(value=="on" || value=="off")on=value=="on";
        }
        if(end==text.npos)break;
        text.remove_prefix(end+1);
    }
    configured.store(on,std::memory_order_relaxed);
}
static int mode(){
    static const int variable=[]{
        const char *v=std::getenv("REINCOMP_PAD_MOVE");
        return !v ? -1 : !*v || !std::strcmp(v,"0") ? 0 : !std::strcmp(v,"change") ? 2 : 1;
    }();
    return variable>=0 ? variable : configured.load(std::memory_order_relaxed);
}
static int count(const char *ns,const char *name,P &first){
    static auto find=reinterpret_cast<P(*)(P)>(registry.at("UnityEngine.Object::FindObjectsOfType"));
    first=nullptr;
    P cls=type(ns,name);
    P items=cls && find?find(il2cpp_type_get_object(il2cpp_class_get_type(cls))):nullptr;
    int n=items?int(invoke("il2cpp_array_length",items)):0;
    if(n)std::memcpy(&first,static_cast<const char *>(items)+il2cpp_array_object_header_size(),sizeof(first));
    return n;
}
static bool activeObject(P object){
    bool on=false;
    return object && value(get(object,"get_isActiveAndEnabled"),on) && on;
}
static P current(){
    P found=controller.target();
    if(activeObject(found))return found;
    if(!panBattle)panning=false;
    controller.set(nullptr,true);
    const auto now=GetTickCount64();
    if(now<nextFind)return nullptr;
    nextFind=now+1000;
    P first=nullptr,run=nullptr;
    const int n=count("Dark.Animation","ActorControllerWithGesturePan",first);
    const bool active=activeObject(first);
    const int runs=active?count("Dark.View.HeadUpDisplay.Menu","AutoRunButtonAction",run):0;
    if(active)controller.set(first,true);
    autoRun.set(run,true);
    if(auto f=probeLog()){
        P transition=nullptr;
        const int transitions=count("Adam.Framework.Gameplay.Paradigm.StateMachine.StateBehaviours","TransitionGesturePan",transition);
        std::fprintf(f,"find controllers=%d active=%d autoRun=%d transitionGesturePan=%d\n",n,int(active),runs,transitions);
        std::fflush(f);
    }
    return active?first:nullptr;
}
// The real-time battle's free run follows this listener on the movement pan (Dark.Game.TurnBattle).
static P battle(){
    P found=detector.target();
    if(activeObject(found))return found;
    if(panBattle)panning=false;
    detector.set(nullptr,true);
    static ULONGLONG next=0;
    const auto now=GetTickCount64();
    if(now<next)return nullptr;
    next=now+1000;
    P first=nullptr;
    const int n=count("Dark.Game.TurnBattle","TurnBattleGesturePanDetector",first);
    const bool active=activeObject(first);
    if(active)detector.set(first,true);
    if(auto f=probeLog()){std::fprintf(f,"find battleDetectors=%d active=%d\n",n,int(active));std::fflush(f);}
    return active?first:nullptr;
}
static P data(){
    if(P d=panData.target())return d;
    static P cls=type("Adam.Framework.HumanInterfaceDevice.Gesture","GesturePanData");
    P d=cls?reinterpret_cast<P>(invoke("il2cpp_object_new",cls)):nullptr;
    if(!d || !call(cls,d,".ctor",{}))return nullptr;
    panData.set(d,false);
    return d;
}
static float pixelsPerCm(){
    static float value=[]{
        float result=0,one=1;
        P out=nullptr;
        if(call(type("Adam.Framework.Core","Display"),nullptr,"GetCentimetersToPixels",{&one},&out))desktop_skip::value(out,result);
        return result>0?result:160.f/2.54f;
    }();
    return value;
}
static bool send(P actor,P pan,const char *method){
    const bool ok=call(classOf(actor),actor,method,{pan});
    if(!ok)if(auto f=probeLog()){std::fprintf(f,"%s failed\n",method);std::fflush(f);}
    return ok;
}
static void report(P actor,const char *what,const float *dir,int level){
    auto f=probeLog();
    if(!f)return;
    if(actor==detector.target()){
        bool on=false;int got=-1;float input[2]{};
        value(get(actor,"IsRecognizing"),on);
        value(get(actor,"GetCurrentInputLevel"),got);
        value(get(actor,"GetCurrentInputDirection"),input);
        std::fprintf(f,"frame=%d battle %s dir=%.0f,%.0f level=%d -> recognizing=%d input=%.0f,%.0f level=%d\n",
            frames,what,dir[0],dir[1],level,int(on),input[0],input[1],got);
        std::fflush(f);
        return;
    }
    int panLevel=-1;float velocity[3]{},input[2]{};
    bool run=false,pause=false;
    value(get(actor,"GetPanLevel"),panLevel);
    value(get(actor,"GetVelocity"),velocity);
    value(get(actor,"GetInputDirection"),input);
    value(get(actor,"IsRun"),run);
    value(get(actor,"IsPause"),pause);
    std::fprintf(f,"frame=%d %s dir=%.0f,%.0f level=%d -> panLevel=%d input=%.0f,%.0f run=%d pause=%d velocity=%.2f,%.2f,%.2f\n",
        frames,what,dir[0],dir[1],level,panLevel,input[0],input[1],int(run),int(pause),velocity[0],velocity[1],velocity[2]);
    std::fflush(f);
}
// REINCOMP_PAD_MOVE_SCRIPT: a fixed 14-second left-stick timeline in place of a controller, for checks
// with no pad. It runs while movement-script.on exists beside the player; the input side then treats it
// as a connected pad, so the field, battles and menus all see it. Returns 1 while it runs.
#if defined(_WIN32) && !defined(PAD_RESOLVER_BUILD)
PAD_EXPORT int DesktopPadScript(float *x,float *y,int *walk){
    static bool playing=false;
    static ULONGLONG checkAt=0,start=0;
    const auto now=GetTickCount64();
    if(now>=checkAt){
        checkAt=now+500;
        const bool on=GetFileAttributesA("movement-script.on")!=INVALID_FILE_ATTRIBUTES;
        if(on && !playing)start=now;
        if(on!=playing)if(auto f=probeLog()){std::fprintf(f,"frame=%d script %s\n",frames,on?"on":"off");std::fflush(f);}
        playing=on;
    }
    if(!playing)return 0;
    struct Step {ULONGLONG until; float x,y; int walk; const char *name;};
    static constexpr Step steps[]={{2000,1,0,0,"right"},{3000,0,0,0,"rest"},{5000,0,1,0,"up"},{6000,0,0,0,"rest"},
        {8000,-.4f,0,0,"left-half"},{9000,0,0,0,"rest"},{11000,0,-1,1,"down-walk"},{12000,0,0,0,"rest"},{14000,.7071f,.7071f,0,"diagonal"}};
    const Step *step=steps;
    while((now-start)%14000>=step->until)++step;
    static const Step *previous=nullptr;
    if(step!=previous)if(auto f=probeLog()){std::fprintf(f,"frame=%d script %s\n",frames,step->name);std::fflush(f);}
    previous=step;
    *x=step->x;*y=step->y;*walk=step->walk;
    return 1;
}
#endif
// x, y: the stick, right and up positive, length up to 1. walk: keep to walking pace.
// Add 2 to walk in a real-time battle: the stick then goes to the battle's pan listener.
// Returns 1 when the field's controller or the battle took the stick, so the player makes no touch of it.
PAD_EXPORT int DesktopPadMove(float x,float y,int walk){
    const int movement=mode();
    const bool inBattle=(walk&2)!=0;
    const bool idle=!movement || (x==0 && y==0);
    if(panning && (idle || panBattle!=inBattle)){
        // Release the original listener even on disconnect, a settings change or a scene switch.
        P actor=(panBattle?detector:controller).target(),pan=panData.target();
        if(pan && activeObject(actor)){
            float zero[2]{};
            call(classOf(pan),pan,"set_Direction",{zero});
            int none=0;call(classOf(pan),pan,"set_PanLevel",{&none});
            send(actor,pan,"GestureOnEnd");
            report(actor,"end",zero,0);
        }
        panning=false;
    }
    // Phones only forward an owned stick. Field focus already refreshes the controller
    // handle, so retain ownership without another Unity lookup on centered samples.
    if(idle)return movement && (inBattle?detector:controller).id;
    ++frames;
    walk&=1;
    P actor=inBattle?battle():current();
    if(!actor)return 0;
    P pan=data();
    if(!pan)return 0;
    static float radiusCm=[]{const char *v=std::getenv("REINCOMP_PAD_MOVE_CM");return v?float(std::atof(v)):2.f;}();
    float dir[2]={x*radiusCm*pixelsPerCm(),y*radiusCm*pixelsPerCm()};
    int level=0;
    P gesture=screenObjectField(actor,inBattle?"_gesturePan":"_gesture");
    P out=nullptr;
    if(!gesture || !call(classOf(gesture),gesture,"GetPanLevel",{dir},&out) || !value(out,level))level=1;
    if(walk)level=std::min(level,1);
    call(classOf(pan),pan,"set_Direction",{dir});
    call(classOf(pan),pan,"set_PanLevel",{&level});
    if(!panning){
        int none=0;
        call(classOf(pan),pan,"set_PanLevel",{&none});
        send(actor,pan,"GestureOnBegin");
        if(P run=inBattle?nullptr:autoRun.target())call(classOf(run),run,"OnMoveStart",{pan});
        call(classOf(pan),pan,"set_PanLevel",{&level});
        report(actor,"begin",dir,level);
        panning=true;panBattle=inBattle;lastLevel=-1;
    }
    const bool changed=level!=lastLevel || std::fabs(dir[0]-lastDir[0])>.5f || std::fabs(dir[1]-lastDir[1])>.5f;
    if(movement==1 || changed){
        send(actor,pan,"GestureOnRecognize");
        if(changed || frames%30==0)report(actor,"recognize",dir,level);
    }else if(frames%30==0)report(actor,"held",dir,level);
    lastDir[0]=dir[0];lastDir[1]=dir[1];lastLevel=level;
    return 1;
}
// Native movement is on: the input side holds the stick for the frames a pad connects (pad-native.h).
PAD_EXPORT int DesktopPadMoving(){return mode()!=0;}
}
